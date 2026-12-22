# SPDX-License-Identifier: GPL-3.0-only
"""The OpenAPI description of the API without a running service (step 4.1).

The frontend generates its TypeScript types from it (``npm run api`` in ``frontend/``):

    uv run python -m reifeos.api.openapi > ../frontend/openapi.json

A test of the backend checks that ``frontend/openapi.json`` is up to date.
"""

import json
import sys
from typing import Any, cast

from reifeos import __version__
from reifeos.api.app import create_app
from reifeos.api.context import ApiContext
from reifeos.config import ApiSettings
from reifeos.core.events import EventLog
from reifeos.db import Database


def schema() -> dict[str, Any]:
    """What ``/api/openapi.json`` of the service delivers."""
    # building the description touches neither the database nor the events
    context = ApiContext(
        db=cast(Database, None),
        settings=ApiSettings(),
        events=cast(EventLog, None),
        version=__version__,
        hardware="simulator",
        started_at=0,
    )
    return create_app(context, web=False).openapi()


def main() -> None:
    json.dump(schema(), sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
