-- SPDX-License-Identifier: GPL-3.0-only
-- Initial schema of ReifeOS.
--
-- Conventions:
--   * every table is STRICT, so a wrong type is an error instead of silently stored text
--   * timestamps are UTC unix seconds (INTEGER), like Pi-Ager
--   * temperatures in degrees Celsius, relative humidity in percent, weights in grams
--   * JSON columns are checked with json_valid() and validated again in the code

-- Settings: one row per key, value as JSON. Related keys are always written together
-- in one transaction, so a half-saved settings page cannot happen.
CREATE TABLE settings (
    key        TEXT    PRIMARY KEY,
    value      TEXT    NOT NULL CHECK (json_valid(value)),
    updated_at INTEGER NOT NULL
) STRICT;

-- Aging programs (Pi-Ager: "Reifetabellen") and their phases.
CREATE TABLE programs (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    description TEXT    NOT NULL DEFAULT '',
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
) STRICT;

-- A NULL setpoint keeps the value of the previous phase, as in Pi-Ager.
-- Durations and periods of the fans are in seconds, with Pi-Ager's meaning.
CREATE TABLE program_phases (
    program_id             INTEGER NOT NULL REFERENCES programs (id) ON DELETE CASCADE,
    position               INTEGER NOT NULL CHECK (position >= 1),
    duration_hours         INTEGER CHECK (duration_hours IS NULL OR duration_hours > 0),
    mode                   INTEGER CHECK (mode IS NULL OR mode >= 0),
    temperature            REAL    CHECK (temperature IS NULL OR temperature BETWEEN -20 AND 60),
    humidity               REAL    CHECK (humidity IS NULL OR humidity BETWEEN 0 AND 100),
    circulation_duration_s INTEGER CHECK (circulation_duration_s IS NULL OR circulation_duration_s >= 0),
    circulation_period_s   INTEGER CHECK (circulation_period_s IS NULL OR circulation_period_s >= 0),
    exhaust_duration_s     INTEGER CHECK (exhaust_duration_s IS NULL OR exhaust_duration_s >= 0),
    exhaust_period_s       INTEGER CHECK (exhaust_period_s IS NULL OR exhaust_period_s >= 0),
    comment                TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (program_id, position)
) STRICT, WITHOUT ROWID;

-- Calibration per device ("scale_1", "meat_probe_3", ...), parameters as JSON.
CREATE TABLE calibrations (
    device     TEXT    PRIMARY KEY,
    value      TEXT    NOT NULL CHECK (json_valid(value)),
    updated_at INTEGER NOT NULL
) STRICT;

-- Measurements: one row per sample, NULL where a sensor is missing or failed.
CREATE TABLE measurements (
    id              INTEGER PRIMARY KEY,
    ts              INTEGER NOT NULL,
    temperature     REAL,
    humidity        REAL,
    temperature_ext REAL,
    humidity_ext    REAL,
    meat_1          REAL,
    meat_2          REAL,
    meat_3          REAL,
    meat_4          REAL,
    weight_1        REAL,
    weight_2        REAL
) STRICT;
CREATE INDEX measurements_ts ON measurements (ts);

-- Every switching of a relay, with the reason (e.g. "control", "manual", "defrost").
CREATE TABLE relay_changes (
    id     INTEGER PRIMARY KEY,
    ts     INTEGER NOT NULL,
    relay  TEXT    NOT NULL,
    state  INTEGER NOT NULL CHECK (state IN (0, 1)),
    reason TEXT    NOT NULL DEFAULT ''
) STRICT;
CREATE INDEX relay_changes_ts ON relay_changes (ts);

-- Events: phase changes, alarms, sensor failures, service starts, ...
-- The user interface renders them from kind and data; message is a plain-text detail.
CREATE TABLE events (
    id              INTEGER PRIMARY KEY,
    ts              INTEGER NOT NULL,
    kind            TEXT    NOT NULL,
    severity        TEXT    NOT NULL CHECK (severity IN ('info', 'warning', 'alarm')),
    message         TEXT    NOT NULL DEFAULT '',
    data            TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(data)),
    acknowledged_at INTEGER
) STRICT;
CREATE INDEX events_ts ON events (ts);
