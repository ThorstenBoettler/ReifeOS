-- SPDX-License-Identifier: GPL-3.0-only
-- Runs of aging programs (step 2.6).
--
-- The user starts a run (start_phase, start_hour), the service advances it (phase,
-- phase_elapsed_s) and ends it. The phases are copied at the start, so editing or
-- deleting the program does not change a run that is already going. phase stays NULL
-- until the service has picked the run up. Both sides only ever update their own
-- columns of a running row, so a stop can never be overwritten by the service.
CREATE TABLE program_runs (
    id              INTEGER PRIMARY KEY,
    program_id      INTEGER REFERENCES programs (id) ON DELETE SET NULL,
    program_name    TEXT    NOT NULL,
    phases          TEXT    NOT NULL CHECK (json_valid(phases)),
    start_phase     INTEGER NOT NULL CHECK (start_phase >= 1),
    start_hour      INTEGER NOT NULL CHECK (start_hour >= 1),
    started_at      INTEGER NOT NULL,
    phase           INTEGER CHECK (phase IS NULL OR phase >= 1),
    phase_elapsed_s REAL    NOT NULL DEFAULT 0 CHECK (phase_elapsed_s >= 0),
    updated_at      INTEGER NOT NULL,
    ended_at        INTEGER,
    end_reason      TEXT    NOT NULL DEFAULT ''
                    CHECK (end_reason IN ('', 'finished', 'stopped', 'failed')),
    CHECK ((ended_at IS NULL) = (end_reason = ''))
) STRICT;

-- At most one run at a time.
CREATE UNIQUE INDEX program_runs_running ON program_runs ((ended_at IS NULL))
    WHERE ended_at IS NULL;
