# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos climate``: the control settings in words, with every switching point.

Covers the climate control, the timers of fans, light and UV light, defrosting and the
check of the compressor.

Meant for checking on the Pi that an import arrived as intended. The switching points
are computed from the same parameters the control uses.
"""

from reifeos.control.climate import (
    ClimateParameters,
    Dehumidification,
    Mode,
    dehumidifying_off_at,
    dehumidifying_on_at,
    humidifier_off_at,
    humidifier_on_at,
)
from reifeos.control.settings import CompressorCheckSettings, ControlSetup, DefrostSettings
from reifeos.control.timers import FanTimer, LightMode, LightTimer, TimerParameters

MODE_NAMES = {
    Mode.COOLING: "Kühlen",
    Mode.COOLING_HUMIDIFYING: "Kühlen mit Befeuchtung",
    Mode.HEATING_HUMIDIFYING: "Heizen mit Befeuchtung",
    Mode.AUTOMATIC: "Automatik mit Befeuchtung",
    Mode.AUTOMATIC_DEHUMIDIFYING: "Automatik mit Be- und Entfeuchtung",
}
DEHUMIDIFICATION_NAMES = {
    Dehumidification.EXHAUST: "über die Abluft",
    Dehumidification.EXHAUST_AND_DEHUMIDIFIER: "über Abluft und Entfeuchter",
    Dehumidification.DEHUMIDIFIER: "über den Entfeuchter",
}
OFF = "bleibt aus"


def _number(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _temp(value: float) -> str:
    return f"{_number(value)} °C"


def _hum(value: float) -> str:
    return f"{_number(value)} %"


def temperature_lines(p: ClimateParameters) -> list[tuple[str, str]]:
    sp, co, ho = p.setpoint_temperature, p.cooling_hysteresis_offset, p.heating_hysteresis_offset
    ch, hh = p.cooling_hysteresis / 2, p.heating_hysteresis / 2
    delay = f", danach mindestens {p.compressor_delay_s} s aus" if p.compressor_delay_s else ""
    if p.mode in (Mode.COOLING, Mode.COOLING_HUMIDIFYING):
        cooling = f"ein ab {_temp(sp + ch + co)}, aus bei {_temp(sp - ch + co)}{delay}"
        return [("Kühlung", cooling), ("Heizung", OFF)]
    if p.mode == Mode.HEATING_HUMIDIFYING:
        heating = f"ein bei {_temp(sp - ch + ho)}, aus ab {_temp(sp + ch + ho)}"
        return [("Kühlung", OFF), ("Heizung", heating)]
    # automatic, outside warmer than the setpoint (or no external sensor)
    cooling_off = max(sp - ch + co, sp + ho - hh)
    heating_off = min(sp + hh + ho, sp + ch + co)
    return [
        ("Kühlung", f"ein ab {_temp(sp + ch + co)}, aus bei {_temp(cooling_off)}{delay}"),
        ("Heizung", f"ein bei {_temp(sp - hh + ho)}, aus ab {_temp(heating_off)}"),
        ("", "Ist es außen kälter als der Sollwert, tauschen beide die Hysterese."),
    ]


def humidity_lines(p: ClimateParameters) -> list[tuple[str, str]]:
    if p.mode == Mode.COOLING:
        return [("Befeuchter", OFF), ("Entfeuchten", OFF)]
    humidifier = (
        f"ein bei {_hum(humidifier_on_at(p))}, aus ab {_hum(humidifier_off_at(p))}, "
        f"gesperrt solange die Kühlung läuft und {p.humidifier_delay_min} min danach"
    )
    if p.mode != Mode.AUTOMATIC_DEHUMIDIFYING:
        return [("Befeuchter", humidifier), ("Entfeuchten", OFF)]
    dehumidifying = (
        f"ab {_hum(dehumidifying_on_at(p))} bis {_hum(dehumidifying_off_at(p))} "
        f"{DEHUMIDIFICATION_NAMES[p.dehumidification]}"
    )
    lines = [("Befeuchter", humidifier), ("Entfeuchten", dehumidifying)]
    if p.dehumidification != Dehumidification.EXHAUST:
        lines.append(("", f"Der Entfeuchter läuft {p.dehumidifier_delay_min} min nach."))
    if p.dehumidification != Dehumidification.DEHUMIDIFIER:
        if p.humidity_check:
            check = (
                "Abluft nur, wenn die Luft außen trockener ist (absolute Feuchte, "
                f"{_number(p.humidity_check_hysteresis)} g/m³ Abstand)"
            )
        else:
            check = "Abluft ohne Vergleich der Feuchte innen und außen"
        lines.append(("", check))
    return lines


def _duration(seconds: int) -> str:
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{seconds // 3600} h"
    if seconds % 60 == 0:
        return f"{seconds // 60} min"
    return f"{seconds} s"


def fan_timer_text(timer: FanTimer) -> str:
    if timer.on_s == 0:
        return "Timer: aus"
    if timer.off_s == 0:
        return "Timer: immer an"
    return f"Timer: {_duration(timer.on_s)} an, {_duration(timer.off_s)} Pause"


def light_timer_text(timer: LightTimer) -> str:
    if timer.mode == LightMode.OFF or timer.on_s == 0:
        return "aus"
    if timer.mode == LightMode.DAILY:
        at = f"{timer.switch_on_hour:02d}:{timer.switch_on_minute:02d}"
        return f"täglich ab {at} Uhr für {_duration(timer.on_s)}"
    if timer.off_s == 0:
        return "immer an"
    return f"{_duration(timer.on_s)} an, {_duration(timer.off_s)} aus, beginnt beim Start mit „an“"


def timer_lines(p: TimerParameters) -> list[tuple[str, str]]:
    uv = light_timer_text(p.uv)
    if not p.uv_enabled:
        uv = f"pausiert, bleibt aus (Timer: {uv})"
    elif p.uv_circulation and uv != "aus":
        uv += ", die Umluft läuft mit"
    return [
        ("Umluft", f"läuft mit Kühlung, Heizung und Befeuchter; {fan_timer_text(p.circulation)}"),
        ("Abluft", fan_timer_text(p.exhaust)),
        ("UV-Licht", uv),
        ("Licht", light_timer_text(p.light)),
    ]


def defrost_text(defrost: DefrostSettings | None, problem: str, setpoint: float) -> str:
    if defrost is None:
        return f"aus ({problem})" if problem else "aus (keine Einstellungen)"
    if not defrost.active:
        return "aus"
    if setpoint >= defrost.temperature_limit:
        return f"aus, weil der Sollwert nicht unter {_temp(defrost.temperature_limit)} liegt"
    circulation = "Umluft an" if defrost.circulation else "Umluft aus"
    return (
        f"alle {defrost.cycle_hours} h bis {_temp(setpoint + defrost.temperature_offset)}: "
        f"Kühlung aus, Heizung an, {circulation}"
    )


def compressor_check_text(check: CompressorCheckSettings | None, problem: str) -> str:
    if check is None:
        return f"aus ({problem})" if problem else "aus (keine Einstellungen)"
    if not check.active:
        return "aus"
    return (
        f"Alarm, wenn der Kompressor nicht dem Relais folgt (Grenze {_number(check.threshold_a, 2)}"
        f" A), alle {check.repeat_min} min wiederholt; nur mit Stromsensor (current_sensor)"
    )


def describe(setup: ControlSetup) -> list[str]:
    """The lines ``reifeos climate`` prints."""
    if setup.climate is None:
        return [f"Regelung aus: {setup.problem}"]
    p = setup.climate.parameters()
    rows = [
        ("Betriebsart", f"{int(p.mode)} {MODE_NAMES[p.mode]}"),
        ("Sollwerte", f"{_temp(p.setpoint_temperature)}, {_number(p.setpoint_humidity, 0)} %"),
        *temperature_lines(p),
        *humidity_lines(p),
    ]
    if setup.timers is not None:
        rows += timer_lines(setup.timers.parameters())
    else:
        rows += [
            ("Umluft", "läuft mit Kühlung, Heizung und Befeuchter"),
            ("Abluft", "nur zum Entfeuchten"),
            ("UV-Licht", OFF),
            ("Licht", OFF),
            ("", setup.timers_problem or "Es gibt keine Einstellungen für die Zeitsteuerung."),
        ]
    rows += [
        ("Abtauen", defrost_text(setup.defrost, setup.defrost_problem, p.setpoint_temperature)),
        (
            "Stromprüfung",
            compressor_check_text(setup.compressor_check, setup.compressor_check_problem),
        ),
    ]
    offsets = setup.humidity_offsets
    rows.append(
        (
            "Feuchte-Offset",
            f"innen {_hum(offsets.get('climate', 0.0))}, "
            f"außen {_hum(offsets.get('climate_external', 0.0))}",
        )
    )
    width = max(len(label) for label, _ in rows) + 2
    lines = [f"Regelung (Quelle: {setup.source})"]
    lines += [f"  {label:<{width}}{text}" for label, text in rows]
    lines.append(
        "Noch nicht dabei: Schalter am Schrank (Schritt 2.7), Licht von Hand (Display und "
        "API, Schritte 2.10 und 3.2)."
    )
    return lines
