# SPDX-License-Identifier: GPL-3.0-only
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from reifeos import __version__
from reifeos.cli import EXIT_CONFIG, EXIT_FAILURE, EXIT_OK, main
from reifeos.db import settings
from reifeos.db.database import connect
from reifeos.db.migrate import migrate
from reifeos.hardware import HardwareUnavailableError, gpio
from reifeos.hardware.gpio import GpioRelayBoard


def test_version_is_set() -> None:
    assert __version__ != "0+unknown"


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_without_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: reifeos" in capsys.readouterr().out


def test_config_command_shows_effective_settings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "reifeos.toml"
    path.write_text('data_dir = "state"\n', encoding="utf-8")
    assert main(["--config", str(path), "config"]) == 0
    out = capsys.readouterr().out
    shown = json.loads(out.split("\n# ")[0])
    assert shown["data_dir"] == str(tmp_path / "state")
    assert shown["hardware"]["backend"] == "simulator"
    assert f"# Datenbank: {tmp_path / 'state' / 'reifeos.sqlite3'}" in out


def test_commands_say_that_their_data_are_those_of_the_demo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "reifeos.toml"
    path.write_text('data_dir = "state"\n[hardware]\ndemo = true\n', encoding="utf-8")
    assert main(["--config", str(path), "config"]) == 0
    shown = capsys.readouterr()
    assert f"# Datenbank: {tmp_path / 'state' / 'demo' / 'reifeos.sqlite3'}" in shown.out
    assert "Der Demo-Modus ist an." in shown.err

    path.write_text('data_dir = "state"\n', encoding="utf-8")
    main(["--config", str(path), "config"])
    assert "Demo-Modus" not in capsys.readouterr().err


def test_missing_config_file_exits_with_config_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(tmp_path / "nope.toml"), "run"]) == EXIT_CONFIG
    assert "nicht gefunden" in capsys.readouterr().err


def test_run_fails_cleanly_when_data_dir_is_unusable(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    path = tmp_path / "reifeos.toml"
    path.write_text(f'data_dir = "{blocker}"\n', encoding="utf-8")
    assert main(["--config", str(path), "run"]) == EXIT_FAILURE


@pytest.mark.parametrize(
    ("language", "first", "ready", "last"),
    [
        ("de", "startet (Hardware: ", "ReifeOS ist bereit", "ReifeOS ist beendet"),
        ("en", "starting (hardware: ", "ReifeOS ready", "ReifeOS stopped"),
    ],
)
def test_service_process_starts_and_stops_on_sigterm(
    tmp_path: Path, language: str, first: str, ready: str, last: str
) -> None:
    """End to end: the real process, as systemd would start and stop it. Its log is in the
    system language from the first line on."""
    path = tmp_path / "reifeos.toml"
    path.write_text(
        f'data_dir = "{tmp_path / "data"}"\n[api]\nhost = "127.0.0.1"\nport = 0\n',
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("REIFEOS_")}
    (tmp_path / "data").mkdir()
    conn = connect(tmp_path / "data" / "reifeos.sqlite3")
    migrate(conn)
    settings.save(conn, {"system": {"language": language}})
    conn.close()
    with subprocess.Popen(
        [sys.executable, "-m", "reifeos", "--config", str(path), "run"],
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    ) as proc:
        assert proc.stderr is not None
        output = []
        for line in proc.stderr:
            output.append(line)
            if ready in line:
                break
        proc.send_signal(signal.SIGTERM)
        _, rest = proc.communicate(timeout=10)
        output.append(rest)
    log = "".join(output)
    assert proc.returncode == 0, log
    assert first in output[0]
    assert last in log


def test_pi_parts_that_do_not_fit_together_are_a_config_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "reifeos.toml"
    path.write_text(
        f'data_dir = "{tmp_path}"\n[hardware]\nbackend = "raspberry_pi"\n'
        "current_sensor = true\nmeat_probes = 4\n",
        encoding="utf-8",
    )
    assert main(["--config", str(path), "run"]) == EXIT_CONFIG
    assert "höchstens 3 Fleischfühler" in capsys.readouterr().err


def test_pi_backend_without_gpio_fails_and_may_be_restarted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(*, active_low: bool = True, chip: object = None) -> GpioRelayBoard:
        raise HardwareUnavailableError("Die Relais-GPIOs auf /dev/gpiochip0 sind belegt.")

    monkeypatch.setattr(gpio, "open_gpio_relays", busy)
    path = tmp_path / "reifeos.toml"
    path.write_text(
        f'data_dir = "{tmp_path}"\n[hardware]\nbackend = "raspberry_pi"\n', encoding="utf-8"
    )
    # not EXIT_CONFIG: systemd restarts the service, e.g. once `reifeos relay` has ended
    assert main(["--config", str(path), "run"]) == EXIT_FAILURE


def test_climate_command_shows_the_switching_points(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio

    from reifeos.control import ClimateSettings, Mode
    from reifeos.control import settings as control_settings
    from reifeos.db import Database

    async def store() -> None:
        async with Database(tmp_path / "reifeos.sqlite3") as db:
            climate = ClimateSettings(mode=Mode.COOLING_HUMIDIFYING, setpoint_temperature=7)
            await db.write(lambda conn: control_settings.save_climate(conn, climate))
            await db.write(
                lambda conn: control_settings.save_humidity_offsets(conn, {"climate": 1.5})
            )

    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    assert main(["--config", str(config), "climate"]) == EXIT_FAILURE
    assert "Keine Datenbank" in capsys.readouterr().err

    asyncio.run(store())
    assert main(["--config", str(config), "climate"]) == 0
    out = capsys.readouterr().out
    assert "Regelung (Quelle: ReifeOS)" in out
    assert "1 Kühlen mit Befeuchtung" in out
    assert "Kühlung         ein ab 8,3 °C, aus bei 6,7 °C" in out
    assert "Feuchte-Offset  innen 1,5 %, außen 0,0 %" in out


def test_climate_command_without_settings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio

    from reifeos.db import Database

    async def create() -> None:
        async with Database(tmp_path / "reifeos.sqlite3"):
            pass

    asyncio.run(create())
    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    assert main(["--config", str(config), "climate"]) == 0
    assert "Regelung aus: Es gibt noch keine Regelungseinstellungen" in capsys.readouterr().out


def test_settings_command_shows_and_changes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio
    import json

    from reifeos.control import settings as control_settings
    from reifeos.control.monitoring_settings import BuzzerSettings, MonitoringSettings
    from reifeos.db import Database

    async def create() -> None:
        async with Database(tmp_path / "reifeos.sqlite3"):
            pass

    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    base = ["--config", str(config), "settings"]
    assert main([*base, "show"]) == EXIT_FAILURE
    assert "Keine Datenbank" in capsys.readouterr().err

    asyncio.run(create())
    assert main([*base, "show"]) == 0
    shown = json.loads(capsys.readouterr().out)
    defaults = ("monitoring", "mithermometer", "switch", "buzzer", "notifications", "system")
    assert {key: shown.pop(key) for key in defaults} == {
        "monitoring": MonitoringSettings().model_dump(mode="json"),
        "mithermometer": {"warn_after_min": 2},
        "switch": {"light": "none", "uv": "none"},
        "buzzer": BuzzerSettings().model_dump(mode="json"),
        "notifications": {"events": {}},
        "system": {"language": "de"},
    }  # these work with their defaults
    assert shown == dict.fromkeys(("climate", "timers", "defrost", "compressor_check"))

    change = '{"exhaust": {"on_s": 60, "off_s": 120}, "uv_enabled": false}'
    assert main([*base, "set", "timers", change]) == 0
    out = capsys.readouterr().out
    assert "sudo systemctl restart reifeos" in out
    assert main([*base, "show", "timers"]) == 0
    timers = json.loads(capsys.readouterr().out)
    assert timers["exhaust"] == {"on_s": 60, "off_s": 120}
    assert timers["uv_enabled"] is False
    assert timers["circulation"] == {"on_s": 86400, "off_s": 0}  # the default stays

    assert main([*base, "set", "timers", '{"light": {"mode": 9}}']) == EXIT_FAILURE
    assert "nicht geändert: timers.light.mode" in capsys.readouterr().err
    assert main([*base, "set", "climate", "{setpoint: 3}"]) == EXIT_FAILURE
    assert "Kein gültiges JSON" in capsys.readouterr().err
    assert main([*base, "set", "climate", "[1]"]) == EXIT_FAILURE
    assert "JSON-Objekt" in capsys.readouterr().err

    assert main([*base, "set", "climate", '{"setpoint_temperature": 3.5}']) == 0
    capsys.readouterr()

    async def load() -> control_settings.ControlSetup:
        async with Database(tmp_path / "reifeos.sqlite3") as db:
            return await db.read(control_settings.load)

    assert main([*base, "set", "defrost", '{"cycle_hours": 8, "circulation": false}']) == 0
    capsys.readouterr()
    assert main([*base, "show", "defrost"]) == 0
    defrost = json.loads(capsys.readouterr().out)
    assert (defrost["cycle_hours"], defrost["circulation"], defrost["active"]) == (8, False, True)
    assert main([*base, "set", "compressor_check", '{"threshold_a": 0}']) == EXIT_FAILURE
    assert "threshold_a" in capsys.readouterr().err

    assert (
        main([*base, "set", "monitoring", '{"temperature_high": 20, "humidifier_check": true}'])
        == 0
    )
    assert main([*base, "set", "switch", '{"light": "open", "uv": "closed"}']) == 0
    assert main([*base, "set", "buzzer", '{"events": {"power_failed": "long"}}']) == 0
    capsys.readouterr()
    assert main([*base, "set", "monitoring", '{"temperature_low": 25}']) == EXIT_FAILURE
    assert "temperature_low muss kleiner" in capsys.readouterr().err
    assert main([*base, "set", "buzzer", '{"events": {"power_failed": "tröt"}}']) == EXIT_FAILURE
    assert "unbekannte Tonfolge tröt" in capsys.readouterr().err

    setup = asyncio.run(load())
    assert setup.climate is not None and setup.climate.setpoint_temperature == 3.5
    assert setup.monitoring == MonitoringSettings(temperature_high=20, humidifier_check=True)
    assert setup.switch is not None and (setup.switch.light, setup.switch.uv) == ("open", "closed")
    assert setup.buzzer is not None and setup.buzzer.events == {"power_failed": "long"}
    assert setup.timers is not None and setup.timers.exhaust.on_s == 60
    assert setup.defrost is not None and setup.defrost.cycle_hours == 8


def test_program_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import asyncio

    from reifeos.control import ClimateSettings, Mode
    from reifeos.control import settings as control_settings
    from reifeos.db import Database, program_runs, programs
    from reifeos.db.programs import Phase

    phases = [
        Phase(24, mode=1, temperature=18.0, humidity=90.0, comment="Umröten\nmit Rauch"),
        Phase(48, temperature=14.0, circulation_duration_s=600, circulation_period_s=3000),
    ]

    async def create(with_settings: bool) -> None:
        async with Database(tmp_path / "reifeos.sqlite3") as db:
            if with_settings:
                climate = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=7)
                await db.write(lambda conn: control_settings.save_climate(conn, climate))
            else:
                await db.write(lambda conn: programs.create(conn, "Salami", phases))
                await db.write(lambda conn: programs.create(conn, "Kurz", [Phase(2)]))

    async def latest() -> program_runs.ProgramRun | None:
        async with Database(tmp_path / "reifeos.sqlite3") as db:
            return await db.read(program_runs.latest)

    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    base = ["--config", str(config), "program"]
    assert main([*base, "list"]) == EXIT_FAILURE
    assert "Keine Datenbank" in capsys.readouterr().err

    asyncio.run(create(with_settings=False))
    assert main([*base, "list"]) == 0
    out = capsys.readouterr().out
    assert "  Kurz       1 Phase, 2 h" in out
    assert "  Salami    2 Phasen, 72 h, 3 Tage" in out
    assert main([*base, "show", "salami"]) == 0
    out = capsys.readouterr().out
    assert "Phase  1    24 h  Kühlen mit Befeuchtung, 18,0 °C, 90 %" in out
    assert "„Umröten / mit Rauch“" in out
    assert "Phase  2    48 h  14,0 °C, Umluft 10 min an, 50 min Pause" in out
    assert main([*base, "show", "Coppa"]) == EXIT_FAILURE
    assert "Kein Reifeprogramm „Coppa“. Vorhanden: Kurz, Salami" in capsys.readouterr().err
    assert main([*base, "status"]) == 0
    assert "Es lief noch kein Reifeprogramm." in capsys.readouterr().out

    assert main([*base, "start", "Salami"]) == EXIT_FAILURE
    assert "Ohne Regelungseinstellungen läuft kein Programm" in capsys.readouterr().err
    asyncio.run(create(with_settings=True))
    assert main([*base, "start", "Salami", "--phase", "5", "--hour", "50"]) == 0
    out = capsys.readouterr().out
    assert "Phase 5 gibt es nicht, es beginnt mit der letzten." in out
    assert "Phase 2 hat 48 Stunden, es beginnt mit der letzten." in out
    assert "gestartet: Phase 2 von 2, Stunde 48, noch 1 h." in out
    run = asyncio.run(latest())
    assert run is not None and (run.start_phase, run.start_hour, run.phase) == (2, 48, None)
    assert main([*base, "status"]) == 0
    assert "gestartet ab Phase 2, Stunde 48, wartet auf den Dienst" in capsys.readouterr().out
    assert main([*base, "start", "Kurz"]) == EXIT_FAILURE
    assert "Es läuft schon „Salami“" in capsys.readouterr().err

    # while it runs, changing the settings and showing them mention it
    assert main(["--config", str(config), "settings", "set", "climate", '{"mode": 1}']) == 0
    assert "Hinweis: Es läuft das Reifeprogramm „Salami“" in capsys.readouterr().out
    assert main(["--config", str(config), "climate"]) == 0
    assert "Hinweis: Es läuft das Reifeprogramm" in capsys.readouterr().out

    assert main([*base, "stop"]) == 0
    assert "„Salami“ angehalten" in capsys.readouterr().out
    assert main([*base, "stop"]) == 0
    assert "Es läuft kein Reifeprogramm." in capsys.readouterr().out
    assert main([*base, "status"]) == 0
    assert "Zuletzt: „Salami“, angehalten am" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main([*base, "start", "Kurz", "--phase", "0"])
    assert "gezählt wird ab 1" in capsys.readouterr().err

    # with the control stopped, a program only sets its values
    assert main(["--config", str(config), "control", "stop"]) == 0
    capsys.readouterr()
    assert main(["--config", str(config), "climate"]) == 0
    assert capsys.readouterr().out.startswith("Die Regelung ist angehalten")
    assert main([*base, "start", "Kurz"]) == 0
    assert "Hinweis: Die Regelung ist angehalten" in capsys.readouterr().out


def test_program_status_while_it_runs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import asyncio
    import sqlite3

    from reifeos.db import Database, program_runs, programs
    from reifeos.db.programs import Phase

    async def create() -> None:
        def write(conn: sqlite3.Connection) -> None:
            program_id = programs.create(conn, "Salami", [Phase(24), Phase(48, humidity=80.0)])
            program = programs.get(conn, program_id)
            assert program is not None
            run_id = program_runs.start(conn, program, ts=1_800_000_000)
            program_runs.save_progress(conn, run_id, 2, 5 * 3600.0, ts=1_800_000_000)

        async with Database(tmp_path / "reifeos.sqlite3") as db:
            await db.write(write)

    asyncio.run(create())
    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    assert main(["--config", str(config), "program", "status"]) == 0
    out = capsys.readouterr().out
    assert "läuft: Phase 2 von 2, Stunde 6 von 48" in out
    assert "Diese Phase: 80 %" in out
    assert "Letzte Phase, Ende etwa" in out
    assert main(["--config", str(config), "program", "list"]) == 0
    assert "läuft: Phase 2 von 2, Stunde 6" in capsys.readouterr().out


def test_events_command_lists_the_newest_events(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio
    import sqlite3
    from datetime import datetime

    from reifeos.db import Database, history
    from reifeos.db.history import Severity

    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    base = ["--config", str(config), "events"]
    assert main(base) == EXIT_FAILURE
    assert "Keine Datenbank" in capsys.readouterr().err

    async def store(events: list[tuple[str, Severity, str]]) -> None:
        def add(conn: sqlite3.Connection) -> None:
            for n, (kind, severity, message) in enumerate(events):
                history.add_event(conn, kind, severity, message, ts=1_797_890_000 + n)

        async with Database(tmp_path / "reifeos.sqlite3") as db:
            await db.write(add)

    asyncio.run(store([]))
    assert main(base) == 0
    assert capsys.readouterr().out == "Noch keine Ereignisse.\n"

    asyncio.run(
        store(
            [
                ("service_started", "info", ""),
                ("power_failed", "alarm", "Die Stromversorgung ist ausgefallen."),
                ("humidifier_failure", "warning", "Befeuchter?"),
            ]
        )
    )
    assert main([*base, "--limit", "2"]) == 0
    at = datetime.fromtimestamp(1_797_890_001)
    assert capsys.readouterr().out == (
        f"{at:%d.%m. %H:%M:%S}  Alarm    power_failed: Die Stromversorgung ist ausgefallen.\n"
        f"{datetime.fromtimestamp(1_797_890_002):%d.%m. %H:%M:%S}  Warnung  "
        "humidifier_failure: Befeuchter?\n"
    )
    assert main(base) == 0
    assert capsys.readouterr().out.splitlines()[0].endswith("Info     service_started")


def test_control_stops_and_starts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import asyncio
    import sqlite3

    from reifeos.control import operation
    from reifeos.db import Database, program_runs, programs
    from reifeos.db.programs import Phase

    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    base = ["--config", str(config), "control"]
    assert main(base) == EXIT_FAILURE
    assert "Keine Datenbank" in capsys.readouterr().err

    async def create() -> None:
        def write(conn: sqlite3.Connection) -> None:
            program = programs.get(conn, programs.create(conn, "Salami", [Phase(24)]))
            assert program is not None
            program_runs.start(conn, program)

        async with Database(tmp_path / "reifeos.sqlite3") as db:
            await db.write(write)

    asyncio.run(create())
    assert main(base) == 0
    assert capsys.readouterr().out == "Die Regelung läuft.\n"
    assert main([*base, "stop"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Regelung angehalten: die Relais gehen aus, Licht-Taste und Schalter wirken weiter.",
        "Das Reifeprogramm „Salami“ ist mit angehalten.",
        "Der laufende Dienst übernimmt es innerhalb von 10 s.",
    ]
    assert main(base) == 0
    assert "angehalten" in capsys.readouterr().out
    assert main([*base, "stop"]) == 0
    assert "Reifeprogramm" not in capsys.readouterr().out
    assert main([*base, "start"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == "Regelung gestartet."

    async def check() -> tuple[bool, object]:
        async with Database(tmp_path / "reifeos.sqlite3") as db:
            return await db.read(operation.is_running), await db.read(program_runs.running)

    assert asyncio.run(check()) == (True, None)


def test_display_command_without_display(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "reifeos.toml"
    port = tmp_path / "ttyAMA0"
    config.write_text(
        f'data_dir = "{tmp_path}"\n[hardware]\ndisplay_port = "{port}"\n', encoding="utf-8"
    )
    assert main(["--config", str(config), "display"]) == EXIT_FAILURE
    out = capsys.readouterr().out
    assert f"Kein Display an {port}" in out
    assert "enable_uart=1" in out


def test_password_command_sets_and_resets_the_password(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import getpass
    from functools import partial

    from reifeos import passwords
    from reifeos.db import Database, auth, history, users
    from reifeos.db.users import Role

    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    command = ["--config", str(config), "password"]
    answers: list[str] = []

    def answer(prompt: str = "") -> str:
        print(prompt, end="")
        if not answers:
            raise KeyboardInterrupt
        return answers.pop(0)

    monkeypatch.setattr(getpass, "getpass", answer)
    assert main(command) == EXIT_FAILURE
    assert "Keine Datenbank" in capsys.readouterr().err

    db_path = tmp_path / "reifeos.sqlite3"

    async def prepare(name: str, role: Role) -> None:
        async with Database(db_path) as db:
            if name:
                hashed = passwords.hash_password("Schinken123")
                user = await db.write(partial(users.add, name=name, role=role, hashed=hashed))
                token_hash = passwords.token_hash(name)
                await db.write(partial(auth.add_session, token_hash=token_hash, user_id=user.id))

    asyncio.run(prepare("", Role.ADMIN))  # an empty database

    for given, problem in [
        (["kurz"], "Das Passwort braucht mindestens 8 Zeichen."),
        (["Schinken123", "Schinken124"], "Die beiden Eingaben sind verschieden."),
        ([], "Abgebrochen."),
    ]:
        answers[:] = given
        assert main(command) == EXIT_FAILURE
        assert f"reifeos: {problem} Das Passwort bleibt, wie es war." in capsys.readouterr().err

    answers[:] = ["Schinken123", "Schinken123"]
    assert main(command) == EXIT_OK
    out = capsys.readouterr().out
    assert "Neues Passwort: Noch einmal: " in out
    assert "Passwort gesetzt. Damit kann sich „admin“ jetzt anmelden." in out

    answers[:] = ["Salami4567", "Salami4567"]
    assert main(command) == EXIT_OK
    assert "Passwort von „admin“ geändert, 0 Browser abgemeldet." in capsys.readouterr().out

    # with several users it wants to know whose
    asyncio.run(prepare("Anna", Role.VIEWER))
    assert main(command) == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "Es gibt mehrere Benutzer: admin (Admin), Anna (Viewer)." in err
    assert main([*command, "Bernd"]) == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "Einen Benutzer „Bernd“ gibt es nicht. Es gibt: admin, Anna." in err
    answers[:] = ["Coppa45678", "Coppa45678"]
    assert main([*command, "anna"]) == EXIT_OK
    assert "Passwort von „Anna“ geändert, 1 Browser abgemeldet." in capsys.readouterr().out

    async def check() -> None:
        async with Database(db_path) as db:
            for user_id, password in ((1, "Salami4567"), (2, "Coppa45678")):
                hashed = await db.read(partial(users.password_hash, user_id=user_id))
                assert hashed is not None
                assert passwords.verify(hashed, password)
            assert await db.read(auth.count_sessions) == 0
            events = [e for e in await db.read(history.events) if e.kind == "password_set"]
            assert [e.message for e in events] == [
                "Passwort von „Anna“ auf dem Pi gesetzt (reifeos password), 1 Sitzung(en) beendet",
                "Passwort von „admin“ auf dem Pi gesetzt (reifeos password)",
                "Passwort von „admin“ auf dem Pi gesetzt (reifeos password)",
            ]

    asyncio.run(check())
