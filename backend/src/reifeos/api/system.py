# SPDX-License-Identifier: GPL-3.0-only
"""What the service is: version, hardware and since when it runs."""

from fastapi import APIRouter
from pydantic import BaseModel

from reifeos.api.auth import NOT_LOGGED_IN, Context

router = APIRouter(prefix="/api/system", tags=["System"])


class SystemInfo(BaseModel):
    version: str
    hardware: str
    """``simulator`` or ``raspberry_pi``."""
    started_at: int
    """When the service started, unix seconds."""


@router.get(
    "",
    summary="Version, Hardware und Start des Dienstes",
    responses={401: {"description": NOT_LOGGED_IN}},
)
async def get_system(ctx: Context) -> SystemInfo:
    return SystemInfo(version=ctx.version, hardware=ctx.hardware, started_at=ctx.started_at)
