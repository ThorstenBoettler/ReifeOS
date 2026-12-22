# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import dataclass

import pytest

from reifeos.config import CoreSettings
from reifeos.control import (
    ClimateSettings,
    ClimateStrategy,
    CompressorCheckSettings,
    DefrostSettings,
    Dehumidification,
    Mode,
    TimerSettings,
)
from reifeos.control.climate import dehumidifying_on_at, humidifier_off_at, humidifier_on_at
from reifeos.control.defrost import DefrostState
from reifeos.core import CabinetStatus, Core
from reifeos.db import Database
from reifeos.hardware import ClimateReading, Relay
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware


def test_without_settings_everything_stays_off() -> None:
    strategy = ClimateStrategy(None)
    status = CabinetStatus(climate=ClimateReading(30.0, 20.0))
    assert strategy.decide(status) == dict.fromkeys(Relay, False)


def test_a_missing_reading_keeps_the_relays() -> None:
    strategy = ClimateStrategy(ClimateSettings(mode=Mode.COOLING, setpoint_temperature=10))
    assert strategy.decide(CabinetStatus()) == {}


def test_decides_every_relay_light_and_uv_stay_off() -> None:
    strategy = ClimateStrategy(
        ClimateSettings(mode=Mode.COOLING, setpoint_temperature=10),
        protect_compressor_at_start=False,
    )
    decision = strategy.decide(CabinetStatus(climate=ClimateReading(15.0, 70.0)))
    assert set(decision) == set(Relay)
    assert decision[Relay.COOLING] and decision[Relay.CIRCULATION_FAN]
    assert not decision[Relay.LIGHT] and not decision[Relay.UV]


def test_new_settings_apply_at_once() -> None:
    strategy = ClimateStrategy(
        ClimateSettings(mode=Mode.COOLING, setpoint_temperature=20),
        protect_compressor_at_start=False,
    )
    status = CabinetStatus(climate=ClimateReading(15.0, 70.0))
    assert not strategy.decide(status)[Relay.COOLING]
    strategy.apply(ClimateSettings(mode=Mode.COOLING, setpoint_temperature=10))
    assert strategy.parameters is not None and strategy.parameters.setpoint_temperature == 10
    assert strategy.decide(status)[Relay.COOLING]


def test_restart_begins_with_the_compressor_delay_again() -> None:
    """Started again after a stop, as at the start of the service."""
    now = 0.0
    strategy = ClimateStrategy(
        ClimateSettings(mode=Mode.COOLING, setpoint_temperature=10, compressor_delay_s=60),
        clock=lambda: now,
    )
    status = CabinetStatus(climate=ClimateReading(15.0, 70.0))
    assert not strategy.decide(status)[Relay.COOLING]  # the delay at the start
    now = 61.0
    assert strategy.decide(status)[Relay.COOLING]
    strategy.restart()
    now = 100.0
    assert not strategy.decide(status)[Relay.COOLING]
    now = 161.0
    assert strategy.decide(status)[Relay.COOLING]


def test_a_stop_ends_a_running_defrost() -> None:
    strategy = ClimateStrategy(ClimateSettings(mode=Mode.COOLING, setpoint_temperature=4))
    strategy.stop()
    assert strategy.take_events() == []  # nothing ran
    strategy.defrost_state = DefrostState(cycle_start=0.0, cycle_s=6 * 3600, defrosting=True)
    strategy.stop()
    assert not strategy.defrosting
    (event,) = strategy.take_events()
    assert (event.kind, event.message) == (
        "defrost_stopped",
        "Abtauen beendet, die Regelung wurde angehalten",
    )


def test_a_twin_decides_on_its_own() -> None:
    """The comparison with Pi-Ager tries other readings on a twin (step 2.12)."""
    now = 0.0
    strategy = ClimateStrategy(
        ClimateSettings(mode=Mode.COOLING, setpoint_temperature=10, compressor_delay_s=60),
        TimerSettings.model_validate({"circulation": {"on_s": 300, "off_s": 600}}),
        DefrostSettings(cycle_hours=1),
        CompressorCheckSettings(),
        clock=lambda: now,
        protect_compressor_at_start=False,
    )
    warm = CabinetStatus(climate=ClimateReading(12.0, 70.0))
    assert strategy.decide(warm)[Relay.COOLING]
    twin = strategy.twin()
    now = 30.0
    cold = CabinetStatus(
        climate=ClimateReading(8.0, 70.0), relays={**warm.relays, Relay.COOLING: True}
    )
    assert not twin.decide(cold)[Relay.COOLING]  # the twin switches off and waits
    assert twin.state.compressor_delay_running
    assert not strategy.state.compressor_delay_running
    assert strategy.timer_state is not twin.timer_state
    assert strategy.defrost_state is not twin.defrost_state
    assert strategy.compressor_check_state.relay_history is not (
        twin.compressor_check_state.relay_history
    )
    # the control itself still runs the compressor (on at 11.3 °C, off at 9.7 °C)
    between = CabinetStatus(climate=ClimateReading(10.5, 70.0), relays=cold.relays)
    assert strategy.decide(between)[Relay.COOLING]


@dataclass(frozen=True)
class Scenario:
    settings: ClimateSettings
    heats: bool = False
    """The heater, not the compressor, keeps the temperature."""


SCENARIOS = {
    "Kühlen": Scenario(ClimateSettings(mode=Mode.COOLING, setpoint_temperature=12)),
    "Kühlen mit Befeuchtung": Scenario(
        ClimateSettings(
            mode=Mode.COOLING_HUMIDIFYING, setpoint_temperature=12, setpoint_humidity=80
        )
    ),
    "Heizen mit Befeuchtung": Scenario(
        ClimateSettings(
            mode=Mode.HEATING_HUMIDIFYING, setpoint_temperature=26, setpoint_humidity=70
        ),
        heats=True,
    ),
    "Automatik, kühlt": Scenario(
        ClimateSettings(mode=Mode.AUTOMATIC, setpoint_temperature=12, setpoint_humidity=80)
    ),
    "Automatik, heizt": Scenario(
        ClimateSettings(mode=Mode.AUTOMATIC, setpoint_temperature=24, setpoint_humidity=75),
        heats=True,
    ),
    "Be- und Entfeuchtung": Scenario(
        ClimateSettings(
            mode=Mode.AUTOMATIC_DEHUMIDIFYING, setpoint_temperature=12, setpoint_humidity=60
        )
    ),
    "Be- und Entfeuchtung, nur Abluft": Scenario(
        ClimateSettings(
            mode=Mode.AUTOMATIC_DEHUMIDIFYING,
            setpoint_temperature=12,
            setpoint_humidity=60,
            dehumidification=Dehumidification.EXHAUST,
            humidity_check=False,
        )
    ),
}


@pytest.mark.parametrize("scenario", SCENARIOS.values(), ids=SCENARIOS.keys())
async def test_simulator_holds_the_setpoints(db: Database, scenario: Scenario) -> None:
    """Fertig-wenn of step 2.3, second half: one simulated day in every mode, the core
    with the climate strategy keeps temperature and humidity in their switching bands.

    The simulated room has 20 °C and 55 %; the meat releases moisture.
    """
    now = [0.0]

    def clock() -> float:
        return now[0]

    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, clock=clock)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    strategy = ClimateStrategy(scenario.settings, clock=hardware.clock)
    core = Core(CoreSettings(), hardware, db, strategy=strategy)
    p = strategy.parameters
    assert p is not None

    temperatures, humidities = [], []
    for _ in range(24 * 360):  # every 10 s, as the service measures
        now[0] += 10
        await core.measure_once()
        await core.control_once()
        assert core.status.climate is not None
        if now[0] > 6 * 3600:  # after settling
            temperatures.append(core.status.climate.temperature)
            humidities.append(core.status.climate.humidity)

    offset = p.heating_hysteresis_offset if scenario.heats else p.cooling_hysteresis_offset
    band = p.cooling_hysteresis / 2
    low, high = p.setpoint_temperature - band + offset, p.setpoint_temperature + band + offset
    assert low - 0.1 <= min(temperatures) and max(temperatures) <= high + 0.1
    assert low <= sum(temperatures) / len(temperatures) <= high

    if p.mode == Mode.COOLING:
        return
    top = humidifier_off_at(p)
    if p.mode == Mode.AUTOMATIC_DEHUMIDIFYING:
        top = max(top, dehumidifying_on_at(p))
    # the humidifier waits while the compressor runs, so the humidity may sag a little
    assert humidifier_on_at(p) - 2.5 <= min(humidities) and max(humidities) <= top + 0.5
    assert abs(sum(humidities) / len(humidities) - p.setpoint_humidity) <= 3
