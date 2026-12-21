# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos climate``: the control settings in words, with every switching point.

Covers the climate control, the timers of fans, light and UV light, defrosting and the
check of the compressor, the monitoring, the switch and the buzzer, and the phases of
aging programs with what they change (for ``reifeos program`` and the events of the
program runner).

Meant for checking on the Pi that an import arrived as intended. The switching points
are computed from the same parameters the control uses.
"""

from collections.abc import Mapping

from reifeos.control.climate import (
    ClimateParameters,
    Dehumidification,
    Mode,
    dehumidifying_off_at,
    dehumidifying_on_at,
    humidifier_off_at,
    humidifier_on_at,
)
from reifeos.control.monitoring_settings import BuzzerSettings, MonitoringSettings
from reifeos.control.settings import CompressorCheckSettings, ControlSetup, DefrostSettings
from reifeos.control.switch import SwitchAction
from reifeos.control.timers import FanTimer, LightMode, LightTimer, TimerParameters
from reifeos.db._common import JsonValue
from reifeos.db.programs import Phase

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


def duration_text(seconds: int) -> str:
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{seconds // 3600} h"
    if seconds % 60 == 0:
        return f"{seconds // 60} min"
    return f"{seconds} s"


def fan_text(on_s: int, off_s: int) -> str:
    if on_s == 0:
        return "aus"
    if off_s == 0:
        return "immer an"
    return f"{duration_text(on_s)} an, {duration_text(off_s)} Pause"


def fan_timer_text(timer: FanTimer) -> str:
    return f"Timer: {fan_text(timer.on_s, timer.off_s)}"


def light_timer_text(timer: LightTimer) -> str:
    if timer.mode == LightMode.OFF or timer.on_s == 0:
        return "aus"
    if timer.mode == LightMode.DAILY:
        at = f"{timer.switch_on_hour:02d}:{timer.switch_on_minute:02d}"
        return f"täglich ab {at} Uhr für {duration_text(timer.on_s)}"
    if timer.off_s == 0:
        return "immer an"
    on, off = duration_text(timer.on_s), duration_text(timer.off_s)
    return f"{on} an, {off} aus, beginnt beim Start mit „an“"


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


def monitoring_lines(setup: ControlSetup, mode: Mode) -> list[tuple[str, str]]:
    """Limits, humidifier check, UPS, switch and buzzer (step 2.7); defaults if unset."""
    m = setup.monitoring or MonitoringSettings()
    rows = [
        (
            "Grenzwerte",
            f"Alarm unter {_temp(m.temperature_low)} und über {_temp(m.temperature_high)} "
            f"(Mittel von {m.temperature_average_min} min), erneut erst nach "
            f"{_number(m.temperature_hysteresis)} °C Abstand",
        )
    ]
    if not m.humidifier_check:
        check = "aus"
    elif mode == Mode.COOLING:
        check = "aus in dieser Betriebsart (ohne Befeuchter)"
    else:
        check = (
            f"Warnung, wenn die Feuchte {m.humidifier_check_delay_min} min lang mehr als "
            f"{_hum(m.humidifier_check_tolerance)} unter dem Sollwert bleibt (Mittel von "
            f"{m.humidity_average_min} min)"
        )
    rows.append(("Feuchteprüfung", check))
    if m.shutdown_on_battery_low:
        rows.append(("USV", "fährt herunter, wenn der Akku schwach ist"))
    else:
        rows.append(("USV", "meldet einen schwachen Akku, fährt nicht herunter"))
    if setup.monitoring_problem:
        rows.append(("", f"{setup.monitoring_problem}; es gelten die Standardwerte"))
    rows.append(("Schalter", switch_text(setup)))
    rows.append(("Summer", buzzer_text(setup.buzzer or BuzzerSettings())))
    if setup.buzzer_problem:
        rows.append(("", f"{setup.buzzer_problem}; der Summer bleibt still"))
    return rows


def switch_text(setup: ControlSetup) -> str:
    switch = setup.switch
    if switch is None:
        return (
            f"schaltet nichts ({setup.switch_problem})"
            if setup.switch_problem
            else "schaltet nichts"
        )
    acts: dict[SwitchAction, list[str]] = {}
    for action, what in ((switch.light, "Licht an"), (switch.uv, "UV-Licht aus")):
        if action != SwitchAction.NONE:
            acts.setdefault(action, []).append(what)
    if not acts:
        return "schaltet nichts"
    names = {SwitchAction.OPEN: "offen", SwitchAction.CLOSED: "geschlossen"}
    return ", ".join(f"{names[action]}: {' und '.join(whats)}" for action, whats in acts.items())


def buzzer_text(buzzer: BuzzerSettings) -> str:
    by_pattern: dict[str, list[str]] = {}
    for kind, name in buzzer.events.items():
        by_pattern.setdefault(name, []).append(str(kind))
    if not by_pattern:
        return "still"
    return "; ".join(f"{name} bei {', '.join(kinds)}" for name, kinds in by_pattern.items())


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
    rows += monitoring_lines(setup, p.mode)
    width = max(len(label) for label, _ in rows) + 2
    lines = [f"Regelung (Quelle: {setup.source})"]
    lines += [f"  {label:<{width}}{text}" for label, text in rows]
    lines.append("Licht-Taste am Display: Licht für 10 min an, auch bei angehaltener Regelung.")
    return lines


# --- aging programs (step 2.6) --------------------------------------------------------

FAN_NAMES = {"circulation": "Umluft", "exhaust": "Abluft"}


def mode_text(mode: int) -> str:
    try:
        return MODE_NAMES[Mode(mode)]
    except ValueError:
        return f"Betriebsart {mode}"


def _fan_part(label: str, on_s: int | None, off_s: int | None) -> str | None:
    if on_s is not None and off_s is not None:
        return f"{label} {fan_text(on_s, off_s)}"
    if on_s is not None:
        return f"{label} {duration_text(on_s)} an"
    if off_s is not None:
        return f"{label} {duration_text(off_s)} Pause"
    return None


def phase_text(phase: Phase) -> str:
    """What a phase of a program sets, in words; empty values keep what is set."""
    parts = []
    if phase.mode is not None:
        parts.append(mode_text(phase.mode))
    if phase.temperature is not None:
        parts.append(_temp(phase.temperature))
    if phase.humidity is not None:
        parts.append(f"{_number(phase.humidity, 0)} %")
    for part in (
        _fan_part("Umluft", phase.circulation_duration_s, phase.circulation_period_s),
        _fan_part("Abluft", phase.exhaust_duration_s, phase.exhaust_period_s),
    ):
        if part is not None:
            parts.append(part)
    return ", ".join(parts) or "alles wie zuvor"


def _value_texts(values: Mapping[str, JsonValue]) -> dict[str, str]:
    texts: dict[str, str] = {}
    mode = values.get("mode")
    if isinstance(mode, int):
        texts["mode"] = mode_text(mode)
    temperature = values.get("setpoint_temperature")
    if isinstance(temperature, int | float):
        texts["setpoint_temperature"] = _temp(temperature)
    humidity = values.get("setpoint_humidity")
    if isinstance(humidity, int | float):
        texts["setpoint_humidity"] = f"{_number(humidity, 0)} %"
    for fan, label in FAN_NAMES.items():
        on, off = values.get(f"{fan}.on_s"), values.get(f"{fan}.off_s")
        if isinstance(on, int) and isinstance(off, int):
            texts[fan] = f"{label} {fan_text(on, off)}"
    return texts


def values_text(values: Mapping[str, JsonValue]) -> str:
    """Mode, setpoints and fan timers (:func:`reifeos.control.program.phase_values`)."""
    return ", ".join(_value_texts(values).values())


def changes_text(before: Mapping[str, JsonValue], after: Mapping[str, JsonValue]) -> str:
    """What changed between two sets of :func:`values_text` values, with the old values."""
    old, new = _value_texts(before), _value_texts(after)
    parts = []
    for name, text in new.items():
        if name not in old:
            parts.append(f"{text} (vorher ohne Timer)")
        elif old[name] != text:
            previous = old[name]
            for label in FAN_NAMES.values():
                previous = previous.removeprefix(f"{label} ")
            parts.append(f"{text} (vorher {previous})")
    return ", ".join(parts)
