# SPDX-License-Identifier: GPL-3.0-only
"""30 days of made-up history for the browser tests of the charts (step 4.4).

One measurement a minute, as the Pi stores them: the cabinet cools between 14.5 and
15.5 °C, defrosts every eight hours for 20 minutes, two scales lose weight, a meat probe
follows the air. A pause of two hours on day 12 shows as a gap. Usage::

    uv run --project ../backend python e2e/seed-history.py DATABASE
"""

import math
import sqlite3
import sys
import time

from reifeos.db import history
from reifeos.db.history import Measurement
from reifeos.db.migrate import migrate

DAYS = 30
STEP_S = 60
PAUSE = (12 * 86_400, 12 * 86_400 + 7_200)


def main(path: str) -> None:
    conn = sqlite3.connect(path)
    migrate(conn)
    end = int(time.time()) // STEP_S * STEP_S
    start = end - DAYS * 86_400
    cooling = False
    with conn:
        for ts in range(start, end, STEP_S):
            age = ts - start
            if PAUSE[0] <= age < PAUSE[1]:
                continue
            defrosting = age % 28_800 < 1_200
            phase = age % 1_500 / 1_500  # a cooling cycle every 25 minutes
            temperature = (
                15.0 + 0.5 * math.sin(2 * math.pi * phase) + (0.8 if defrosting else 0)
            )
            switch = not defrosting and phase < 0.5
            if switch != cooling:
                conn.execute(
                    "INSERT INTO relay_changes (ts, relay, state, reason) VALUES (?, ?, ?, ?)",
                    (ts, "cooling", int(switch), "control"),
                )
                cooling = switch
            days = age / 86_400
            history.add_measurement(
                conn,
                Measurement(
                    ts=ts,
                    temperature=round(temperature, 2),
                    humidity=round(80 + 3 * math.sin(2 * math.pi * age / 5_400), 1),
                    temperature_ext=round(
                        19 + 2 * math.sin(2 * math.pi * age / 86_400), 2
                    ),
                    humidity_ext=55.0,
                    meat_1=round(temperature + 0.4, 2),
                    weight_1=round(1_770 * (1 - 0.3 * (1 - math.exp(-days / 12))), 1),
                    weight_2=round(2_140 * (1 - 0.25 * (1 - math.exp(-days / 15))), 1),
                    setpoint_temperature=15.0 if days < 20 else 13.0,
                    setpoint_humidity=80.0 if days < 20 else 75.0,
                    defrosting=1.0 if defrosting else 0.0,
                ),
            )
    conn.close()


if __name__ == "__main__":
    main(sys.argv[1])
