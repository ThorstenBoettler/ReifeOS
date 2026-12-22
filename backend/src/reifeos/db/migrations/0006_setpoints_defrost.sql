-- SPDX-License-Identifier: GPL-3.0-only
-- The setpoints and whether the cabinet was defrosting, with every measurement (step 4.4):
-- the charts draw the setpoint as a dashed line and shade the defrosting. As a mean over
-- a stretch of time, ``defrosting`` (0 or 1) says how much of it was spent defrosting.
-- Measurements from before, and those imported from Pi-Ager, have none.
ALTER TABLE measurements ADD COLUMN setpoint_temperature REAL;
ALTER TABLE measurements ADD COLUMN setpoint_humidity REAL;
ALTER TABLE measurements ADD COLUMN defrosting REAL;
