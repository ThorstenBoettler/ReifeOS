-- SPDX-License-Identifier: GPL-3.0-only
-- Faster lookups for the history of the API (step 3.2): the state of a relay at the start
-- of a chart is its last change before that time.
CREATE INDEX relay_changes_relay_ts ON relay_changes (relay, ts);
