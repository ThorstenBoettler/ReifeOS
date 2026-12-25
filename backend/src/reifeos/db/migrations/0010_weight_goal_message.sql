-- SPDX-License-Identifier: GPL-3.0-only
-- A reached target weight can be a message (0.20.0). Only who enters a target gets one, so
-- it goes to every channel that some event uses already; without any, nothing changes.
UPDATE settings
SET value = json_set(
    value,
    '$.events.weight_goal_reached',
    json((
        SELECT json_group_array(channel)
        FROM (
            SELECT DISTINCT used.value AS channel
            FROM json_each(settings.value, '$.events') AS kind, json_each(kind.value) AS used
            ORDER BY channel
        )
    ))
)
WHERE key = 'notifications'
  AND EXISTS (
      SELECT 1
      FROM json_each(settings.value, '$.events') AS kind, json_each(kind.value)
  );
