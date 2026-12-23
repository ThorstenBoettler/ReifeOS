-- SPDX-License-Identifier: GPL-3.0-only
-- Timelapses: a picture of the cabinet every so often, for a film of the curing (0.5.0).
--
-- The pictures are files beside the database (``timelapse/<id>/<number>.jpg``), here is
-- only what is known about them. AUTOINCREMENT: the number of a deleted timelapse is never
-- used again, because browsers keep the pictures of a timelapse under its number.
CREATE TABLE timelapses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    -- the run it records and ends with; NULL: it goes on until someone stops it
    run_id     INTEGER REFERENCES program_runs (id) ON DELETE SET NULL,
    started_at INTEGER NOT NULL,
    ended_at   INTEGER
) STRICT;

-- At most one is being recorded.
CREATE UNIQUE INDEX timelapses_recording ON timelapses ((ended_at IS NULL))
    WHERE ended_at IS NULL;

CREATE TABLE timelapse_pictures (
    timelapse_id INTEGER NOT NULL REFERENCES timelapses (id) ON DELETE CASCADE,
    number       INTEGER NOT NULL CHECK (number >= 1),
    taken_at     INTEGER NOT NULL,
    bytes        INTEGER NOT NULL CHECK (bytes > 0),
    PRIMARY KEY (timelapse_id, number)
) STRICT, WITHOUT ROWID;
