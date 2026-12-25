# SPDX-License-Identifier: GPL-3.0-only
"""The way from the language of the messages (0.15.0) to the system language (0.18.0)."""

from pathlib import Path

import pytest

from reifeos.control import settings as control_settings
from reifeos.control.monitoring_settings import NotificationSettings
from reifeos.db import settings
from reifeos.db._common import JsonValue
from reifeos.db.database import connect
from reifeos.db.migrate import load_migrations, migrate
from reifeos.logsetup import stored_language


@pytest.mark.parametrize(
    ("before", "language"),
    [
        ({"language": "en", "events": {"power_failed": ["email"]}}, "en"),
        ({"language": "de", "events": {"power_failed": ["email"]}}, "de"),
        ({"events": {"power_failed": ["email"]}}, None),  # stored before 0.15.0
        (None, None),
    ],
)
def test_the_language_of_the_messages_stays(
    tmp_path: Path, before: JsonValue, language: str | None
) -> None:
    path = tmp_path / "alt.sqlite3"
    conn = connect(path)
    try:
        migrate(conn, load_migrations()[:8])
        if before is not None:
            settings.save(conn, {"notifications": before}, 100)
        migrate(conn, load_migrations()[:9])
        setup = control_settings.load(conn)
        assert (setup.notifications_problem, setup.system_problem) == ("", "")
        if before is None:
            assert setup.notifications is None
        else:
            assert setup.notifications == NotificationSettings.model_validate(
                {"events": {"power_failed": ["email"]}}
            )
        stored = None if setup.system is None else setup.system.language
        assert stored == language
    finally:
        conn.close()
    assert stored_language(path) == (language or "de")
