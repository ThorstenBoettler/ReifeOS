-- SPDX-License-Identifier: GPL-3.0-only
-- Users with a role (0.6.0) instead of the one password of step 3.1.
--
-- The password that was set so far becomes the user "admin", and every browser that is
-- logged in stays logged in as that user: after the update nobody is locked out.
-- `name_key` is the name in one form for comparing (NFKC, case folded), so "Anna" and
-- "anna" are the same user.
CREATE TABLE users (
    id            INTEGER PRIMARY KEY,
    name          TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 32),
    name_key      TEXT    NOT NULL UNIQUE,
    role          TEXT    NOT NULL CHECK (role IN ('viewer', 'user', 'admin')),
    password_hash TEXT    NOT NULL CHECK (password_hash LIKE '$argon2%'),
    created_at    INTEGER NOT NULL,
    changed_at    INTEGER NOT NULL,
    last_login_at INTEGER
) STRICT;

INSERT INTO users (id, name, name_key, role, password_hash, created_at, changed_at, last_login_at)
SELECT 1, 'admin', 'admin', 'admin', password_hash, changed_at, changed_at,
       (SELECT max(created_at) FROM sessions)
FROM credentials;

CREATE TABLE user_sessions (
    token_hash   TEXT    PRIMARY KEY CHECK (length(token_hash) = 64),
    user_id      INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at   INTEGER NOT NULL,
    last_used_at INTEGER NOT NULL,
    client       TEXT    NOT NULL DEFAULT ''
) STRICT, WITHOUT ROWID;

INSERT INTO user_sessions (token_hash, user_id, created_at, last_used_at, client)
SELECT token_hash, users.id, sessions.created_at, last_used_at, client FROM sessions, users;

DROP TABLE sessions;
DROP TABLE credentials;
ALTER TABLE user_sessions RENAME TO sessions;
CREATE INDEX sessions_by_user ON sessions (user_id);
