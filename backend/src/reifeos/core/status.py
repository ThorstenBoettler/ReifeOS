# SPDX-License-Identifier: GPL-3.0-only
"""The live state of the cabinet as the core sees it."""

from dataclasses import dataclass, field

from reifeos.hardware import ClimateReading, InputReading, Relay


@dataclass(slots=True)
class CabinetStatus:
    """Latest values; ``None`` means not measured yet or sensor failed."""

    measured_at: float | None = None
    """Wall-clock time (unix seconds) of the latest measurement round."""
    climate: ClimateReading | None = None
    climate_external: ClimateReading | None = None
    meat: tuple[float | None, ...] = ()
    weights: tuple[float | None, ...] = ()
    compressor_current: float | None = None
    """Amperes, from the current sensor if there is one."""
    inputs: InputReading | None = None
    """Switch, UPS and power monitor; ``None`` without them or before the first read."""
    relays: dict[Relay, bool] = field(default_factory=lambda: dict.fromkeys(Relay, False))
    failed_sensors: set[str] = field(default_factory=set)
    safe_state_reasons: set[str] = field(default_factory=set)
    """Why the cabinet is held in the safe state; empty during normal operation."""
    running: bool = True
    """The control runs; stopped (Pi-Ager ``status_pi_ager`` 0) every relay is off,
    except what the switch and the light button turn on."""
    manual_light: bool = False
    """The light button of the display holds the light on."""
    camera_light: bool = False
    """A picture for the timelapse is being taken, the light is on for it."""

    @property
    def safe_state(self) -> bool:
        """The cabinet is held in the safe state (everything off) because of a fault."""
        return bool(self.safe_state_reasons)


class SensorHealth:
    """Counts consecutive failures of one sensor and reports state changes."""

    def __init__(self, threshold: int) -> None:
        self.threshold = threshold
        self.consecutive_failures = 0
        self.failed = False

    def success(self) -> bool:
        """Record a good read; returns ``True`` if the sensor just recovered."""
        self.consecutive_failures = 0
        recovered, self.failed = self.failed, False
        return recovered

    def failure(self) -> bool:
        """Record a failed read; returns ``True`` if the sensor just counts as failed."""
        self.consecutive_failures += 1
        if not self.failed and self.consecutive_failures >= self.threshold:
            self.failed = True
            return True
        return False
