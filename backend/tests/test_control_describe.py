# SPDX-License-Identifier: GPL-3.0-only
from reifeos.control import (
    ClimateSettings,
    CompressorCheckSettings,
    DefrostSettings,
    Dehumidification,
    LightMode,
    Mode,
    TimerSettings,
)
from reifeos.control.describe import describe
from reifeos.control.monitoring_settings import (
    BuzzerSettings,
    EventKind,
    MonitoringSettings,
    SwitchSettings,
)
from reifeos.control.settings import ControlSetup, FanTimerSettings, LightTimerSettings
from reifeos.control.switch import SwitchAction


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


def test_compressor_delay_defrost_and_compressor_check() -> None:
    thorsten = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=7)
    setup = ControlSetup(
        thorsten,
        source="Pi-Ager-Import",
        defrost=DefrostSettings(),
        compressor_check=CompressorCheckSettings(active=False),
    )
    out = "\n".join(describe(setup))
    assert "Kühlung         ein ab 8,3 °C, aus bei 6,7 °C, danach mindestens 60 s aus" in out
    assert "Abtauen         alle 6 h bis 11,0 °C: Kühlung aus, Heizung an, Umluft an" in out
    assert "Stromprüfung    aus" in out
    assert out.endswith(
        "Licht-Taste am Display: Licht für 10 min an, auch bei angehaltener Regelung."
    )

    warm = thorsten.model_copy(update={"setpoint_temperature": 12.0, "compressor_delay_s": 0})
    setup = ControlSetup(
        warm,
        defrost=DefrostSettings(circulation=False),
        compressor_check=CompressorCheckSettings(),
    )
    out = "\n".join(describe(setup))
    assert "Kühlung         ein ab 13,3 °C, aus bei 11,7 °C\n" in out
    assert "Abtauen         aus, weil der Sollwert nicht unter 8,0 °C liegt" in out
    assert (
        "Stromprüfung    Alarm, wenn der Kompressor nicht dem Relais folgt (Grenze 1,00 A)" in out
    )
    assert "nur mit Stromsensor (current_sensor)" in out

    heating = ClimateSettings(mode=Mode.HEATING_HUMIDIFYING, setpoint_temperature=26)
    out = "\n".join(describe(ControlSetup(heating, defrost_problem="kaputt")))
    assert "mindestens" not in out
    assert "Abtauen         aus (kaputt)" in out
    assert "Stromprüfung    aus (keine Einstellungen)" in out
    out = "\n".join(describe(ControlSetup(heating, defrost=DefrostSettings(active=False))))
    assert "Abtauen         aus\n" in out


def test_phases_and_their_changes_in_words() -> None:
    from reifeos.control import describe as texts
    from reifeos.control.program import phase_settings, phase_values
    from reifeos.db.programs import Phase

    assert texts.phase_text(Phase(24)) == "alles wie zuvor"
    assert texts.phase_text(Phase(24, mode=7, circulation_duration_s=600)) == (
        "Betriebsart 7, Umluft 10 min an"
    )
    assert texts.phase_text(Phase(24, exhaust_period_s=0, exhaust_duration_s=0)) == ("Abluft aus")
    assert texts.phase_text(Phase(24, exhaust_period_s=5400)) == "Abluft 90 min Pause"
    climate = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=7.0)
    before = phase_values(climate, None)
    new_climate, timers = phase_settings(Phase(24, circulation_duration_s=600), climate, None)
    after = phase_values(new_climate, timers)
    assert texts.changes_text(before, after) == (
        "Umluft immer an (vorher ohne Timer), Abluft aus (vorher ohne Timer)"
    )


def test_monitoring_switch_and_buzzer_in_words() -> None:
    thorsten = ControlSetup(
        ClimateSettings(mode=Mode.COOLING, setpoint_temperature=7),
        monitoring=MonitoringSettings(humidifier_check=True, shutdown_on_battery_low=True),
        switch=SwitchSettings(light=SwitchAction.OPEN, uv=SwitchAction.OPEN),
        buzzer=BuzzerSettings(
            events={EventKind.UPS_BATTERY_LOW: "short", EventKind.POWER_FAILED: "short"}
        ),
    )
    out = "\n".join(describe(thorsten))
    assert (
        "Grenzwerte      Alarm unter 0,0 °C und über 35,0 °C (Mittel von 40 min), erneut erst "
        "nach 3,0 °C Abstand\n"
    ) in out
    assert "Feuchteprüfung  aus in dieser Betriebsart (ohne Befeuchter)\n" in out
    assert "USV             fährt herunter, wenn der Akku schwach ist\n" in out
    assert "Schalter        offen: Licht an und UV-Licht aus\n" in out
    assert "Summer          short bei ups_battery_low, power_failed\n" in out
    assert "Schalter" not in out.split("Licht-Taste am Display")[1]

    humid = ControlSetup(
        ClimateSettings(mode=Mode.COOLING_HUMIDIFYING),
        monitoring=MonitoringSettings(humidifier_check=True, humidifier_check_tolerance=5),
        switch=SwitchSettings(light=SwitchAction.CLOSED, uv=SwitchAction.OPEN),
        buzzer=BuzzerSettings(
            events={EventKind.DEFROST_STARTED: "long", EventKind.POWER_FAILED: "short"}
        ),
    )
    out = "\n".join(describe(humid))
    assert (
        "Feuchteprüfung  Warnung, wenn die Feuchte 10 min lang mehr als 5,0 % unter dem Sollwert "
        "bleibt (Mittel von 40 min)\n"
    ) in out
    assert "USV             meldet einen schwachen Akku, fährt nicht herunter\n" in out
    assert "Schalter        geschlossen: Licht an, offen: UV-Licht aus\n" in out
    assert "Summer          long bei defrost_started; short bei power_failed\n" in out

    defaults = ControlSetup(
        ClimateSettings(),
        monitoring_problem="kaputt",
        switch_problem="2 ist zu viel",
        buzzer_problem="tröt",
    )
    out = "\n".join(describe(defaults))
    assert "Feuchteprüfung  aus\n" in out
    assert "kaputt; es gelten die Standardwerte" in out
    assert "Schalter        schaltet nichts (2 ist zu viel)\n" in out
    assert "Summer          still\n" in out and "tröt; der Summer bleibt still" in out
    assert "Schalter        schaltet nichts\n" in "\n".join(
        describe(ControlSetup(ClimateSettings()))
    )
