-- SPDX-License-Identifier: GPL-3.0-only
-- Languages an admin has uploaded (0.21.0), beside German and English. `texts` is a JSON
-- object: the id of a text (reifeos.languages.catalog) and its translation.
CREATE TABLE languages (
    code       TEXT    PRIMARY KEY CHECK (code NOT IN ('de', 'en')),
    name       TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 40),
    texts      TEXT    NOT NULL CHECK (json_type(texts) = 'object'),
    changed_at INTEGER NOT NULL
) STRICT;
