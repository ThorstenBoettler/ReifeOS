# SPDX-License-Identifier: GPL-3.0-only
"""The cabinet now: values, relays, faults; start and stop, the light (step 3.2)."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from reifeos.api.common import RESPONSES, CabinetDep
from reifeos.api.programs import RunOut, run_out
from reifeos.cabinet import Cabinet
from reifeos.control import describe
from reifeos.control.climate import absolute_humidity
from reifeos.hardware import ClimateReading

router = APIRouter(prefix="/api", tags=["Betrieb"], responses=RESPONSES)


class Climate(BaseModel):
    temperature: float
    """°C"""
    humidity: float
    """% relative humidity"""
    humidity_abs: float
    """g/m³"""
    battery_v: float | None = None
    """Battery of a wireless sensor (MiThermometer)."""

    @classmethod
    def of(cls, reading: ClimateReading | None) -> "Climate | None":
        if reading is None:
            return None
        return cls(
            temperature=reading.temperature,
            humidity=reading.humidity,
            humidity_abs=absolute_humidity(reading.temperature, reading.humidity),
            battery_v=reading.battery_v,
        )


class Setpoints(BaseModel):
    mode: int
    mode_name: str
    temperature: float
    humidity: float


class Inputs(BaseModel):
    switch_closed: bool
    battery_low: bool
    power_failed: bool


class Status(BaseModel):
    time: float
    """Server time, unix seconds."""
    running: bool
    """The control runs (stopped: every relay off, except light button and switch)."""
    safe_state: list[str]
    """Why the cabinet is held with everything off; empty in normal operation."""
    manual_light: bool
    """The light is held on by hand (display or ``PUT /api/control/light``)."""
    camera_light: bool
    """A picture for the timelapse is being taken, the light is on for it."""
    measured_at: float | None
    climate: Climate | None
    """The latest reading of the cabinet's sensor, with its humidity offset."""
    climate_mean: Climate | None
    """The means over the last minutes, as the display shows them (Pi-Ager)."""
    climate_external: Climate | None
    setpoints: Setpoints | None
    """``null`` without climate settings."""
    defrosting: bool
    meat: list[float | None]
    """Core temperatures per probe, ``null`` where none is plugged in."""
    weights: list[float | None]
    """Grams per scale."""
    compressor_current: float | None
    relays: dict[str, bool]
    failed_sensors: list[str]
    inputs: Inputs | None
    """Switch, UPS and power monitor; ``null`` without them."""
    program: RunOut | None
    """The aging program the service runs, if any."""


def status_of(cabinet: Cabinet, now: float) -> Status:
    state = cabinet.core.status
    shown = cabinet.display_values()
    climate = cabinet.strategy.settings
    mean = None
    if shown.temperature is not None and shown.humidity is not None:
        assert shown.humidity_abs is not None
        mean = Climate(
            temperature=shown.temperature,
            humidity=shown.humidity,
            humidity_abs=shown.humidity_abs,
        )
    runner = cabinet.program
    run = runner.current if runner is not None else None
    inputs = state.inputs
    return Status(
        time=now,
        running=state.running,
        safe_state=sorted(state.safe_state_reasons),
        manual_light=state.manual_light,
        camera_light=state.camera_light,
        measured_at=state.measured_at,
        climate=Climate.of(state.climate),
        climate_mean=mean,
        climate_external=Climate.of(state.climate_external),
        setpoints=Setpoints(
            mode=int(climate.mode),
            mode_name=describe.mode_text(int(climate.mode)),
            temperature=climate.setpoint_temperature,
            humidity=climate.setpoint_humidity,
        )
        if climate is not None
        else None,
        defrosting=cabinet.strategy.defrosting,
        meat=list(state.meat),
        weights=list(state.weights),
        compressor_current=state.compressor_current,
        relays={str(relay): on for relay, on in state.relays.items()},
        failed_sensors=sorted(state.failed_sensors),
        inputs=Inputs(
            switch_closed=inputs.switch_closed,
            battery_low=inputs.battery_low,
            power_failed=inputs.power_failed,
        )
        if inputs is not None
        else None,
        program=run_out(run, cabinet) if run is not None else None,
    )


@router.get("/status", summary="Messwerte, Relais, Störungen und laufendes Programm")
async def get_status(cabinet: CabinetDep) -> Status:
    return status_of(cabinet, cabinet.wall_clock())


class Running(BaseModel):
    model_config = ConfigDict(extra="forbid")

    running: bool


class Light(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool
    """``true`` holds the light on, ``false`` gives it back to the timer."""


@router.put(
    "/control",
    summary="Regelung starten oder anhalten",
    description=(
        "Angehalten sind alle Relais aus, ein Reifeprogramm wird mit angehalten. Licht von "
        "Hand und Schalter wirken weiter."
    ),
)
async def set_running(body: Running, cabinet: CabinetDep) -> Running:
    await cabinet.set_running(body.running, "api")
    return Running(running=cabinet.core.status.running)


@router.put(
    "/control/light",
    summary="Licht von Hand einschalten oder der Zeitsteuerung zurückgeben",
    description="Wie die Licht-Taste am Display; wirkt auch bei angehaltener Regelung.",
)
async def set_light(body: Light, cabinet: CabinetDep) -> Light:
    await cabinet.set_light(body.on)
    return Light(on=cabinet.core.status.manual_light)
