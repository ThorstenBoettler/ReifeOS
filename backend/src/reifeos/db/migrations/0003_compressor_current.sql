-- SPDX-License-Identifier: GPL-3.0-only
-- The current through the compressor (step 2.8), in amperes, from the current sensor on
-- channel 4 of the MCP3204. Pi-Ager stores it as the fourth meat probe (ntc4).
ALTER TABLE measurements ADD COLUMN compressor_current REAL;
