-- SPDX-License-Identifier: GPL-3.0-only
-- Login for the API (step 3.1).
--
-- There is one password and no user names. It is set on the first start (over the API
-- or with `reifeos password`); there is no default password. Only its Argon2 hash is
-- stored.
CREATE TABLE credentials (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    password_hash TEXT    NOT NULL CHECK (password_hash LIKE '$argon2%'),
    changed_at    INTEGER NOT NULL
) STRICT;

-- Logged-in browsers. The cookie holds a random token; only its SHA-256 is stored, so a
-- copy of the database does not let anyone in. A session ends after `session_days`
-- without a request (last_used_at is updated at most once an hour).
CREATE TABLE sessions (
    token_hash   TEXT    PRIMARY KEY CHECK (length(token_hash) = 64),
    created_at   INTEGER NOT NULL,
    last_used_at INTEGER NOT NULL,
    client       TEXT    NOT NULL DEFAULT ''
) STRICT, WITHOUT ROWID;
