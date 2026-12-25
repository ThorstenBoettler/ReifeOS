-- SPDX-License-Identifier: GPL-3.0-only
-- The language of the messages (0.15.0) becomes the system language (0.18.0): it holds for
-- the log of the service too, so it moves out of the settings of the notifications.
INSERT OR IGNORE INTO settings (key, value, updated_at)
SELECT 'system', json_object('language', json_extract(value, '$.language')), updated_at
FROM settings
WHERE key = 'notifications' AND json_extract(value, '$.language') IS NOT NULL;

UPDATE settings SET value = json_remove(value, '$.language') WHERE key = 'notifications';
