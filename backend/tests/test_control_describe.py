# SPDX-License-Identifier: GPL-3.0-only
from reifeos.control import ClimateSettings, Dehumidification, LightMode, Mode, TimerSettings
from reifeos.control.describe import describe
from reifeos.control.settings import ControlSetup, FanTimerSettings, LightTimerSettings


def text(climate: ClimateSettings) -> str:
    return "\n".join(describe(ControlSetup(climate, source="ReifeOS")))


def test_heating_mode() -> None:
    out = text(ClimateSettings(mode=Mode.HEATING_HUMIDIFYING, setpoint_temperature=26))
    assert "Kühlung         bleibt aus" in out
    assert "Heizung         ein bei 24,7 °C, aus ab 26,3 °C" in out
    # humidifier table beyond 22 °C: offset -2, delay 6 min
    assert "Befeuchter      ein bei 76,5 %, aus ab 79,5 %, gesperrt" in out
    assert "und 6 min danach" in out


def test_automatic_mode_shows_pi_agers_switching_points() -> None:
    out = text(ClimateSettings())  # Pi-Ager 4.1.3 defaults: mode 4, 20 °C, 80 %
    assert "Kühlung         ein ab 21,3 °C, aus bei 19,7 °C" in out
    # the heater stops where the compressor starts, as in Pi-Ager
    assert "Heizung         ein bei 17,0 °C, aus ab 21,3 °C" in out
    assert "Entfeuchten     ab 81,0 % bis 79,0 % über Abluft und Entfeuchter" in out
    assert "Der Entfeuchter läuft 0 min nach." in out
    assert "Abluft nur, wenn die Luft außen trockener ist" in out


def test_dehumidifier_only_and_cooling_mode() -> None:
    out = text(
        ClimateSettings(dehumidification=Dehumidification.DEHUMIDIFIER, humidity_check=False)
    )
    assert "über den Entfeuchter" in out and "Abluft" not in out.split("Umluft")[0]
    out = text(ClimateSettings(mode=Mode.COOLING))
    assert "Befeuchter      bleibt aus" in out and "Entfeuchten     bleibt aus" in out


def test_without_settings() -> None:
    assert describe(ControlSetup(None, problem="kaputt")) == ["Regelung aus: kaputt"]


def test_timers() -> None:
    timers = TimerSettings(
        circulation=FanTimerSettings(on_s=600, off_s=3600),
        exhaust=FanTimerSettings(on_s=90, off_s=0),
        uv=LightTimerSettings(mode=LightMode.INTERVAL, on_s=3600, off_s=7200),
        light=LightTimerSettings(
            mode=LightMode.DAILY, on_s=86_400, switch_on_hour=7, switch_on_minute=5
        ),
        uv_circulation=True,
    )
    out = "\n".join(describe(ControlSetup(ClimateSettings(), source="ReifeOS", timers=timers)))
    assert "Umluft          läuft mit Kühlung, Heizung und Befeuchter; Timer: 10 min an, 1 h" in out
    assert "Abluft          Timer: immer an" in out
    assert "UV-Licht        1 h an, 2 h aus, beginnt beim Start mit „an“, die Umluft läuft" in out
    assert "Licht           täglich ab 07:05 Uhr für 24 h" in out

    paused = TimerSettings(uv_enabled=False, exhaust=FanTimerSettings(on_s=0, off_s=45))
    out = "\n".join(describe(ControlSetup(ClimateSettings(), source="ReifeOS", timers=paused)))
    assert "UV-Licht        pausiert, bleibt aus (Timer: immer an)" in out
    assert "Abluft          Timer: aus" in out
    assert "Licht           aus" in out


def test_without_timers() -> None:
    setup = ControlSetup(ClimateSettings(), source="ReifeOS", timers_problem="Zeit kaputt")
    out = "\n".join(describe(setup))
    assert "Licht           bleibt aus" in out and "Zeit kaputt" in out
    assert "Es gibt keine Einstellungen" in "\n".join(describe(ControlSetup(ClimateSettings())))
