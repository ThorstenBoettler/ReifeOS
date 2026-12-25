# SPDX-License-Identifier: GPL-3.0-only
"""Target weights of the scales and when they will be reached (0.19.0)."""

from typing import Annotated

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, ConfigDict, Field

from reifeos import weight_goals
from reifeos.api.common import RESPONSES, CabinetDep, problem
from reifeos.cabinet import Cabinet, NotPossibleError
from reifeos.weight_goals import EMPTY_SCALE_G, Outlook, Weight, WeightGoal

router = APIRouter(prefix="/api/weight-goals", tags=["Zielgewicht"], responses=RESPONSES)

MAX_WEIGHT_G = 1_000_000

NOT_LIGHTER = "Das Zielgewicht muss kleiner sein als das Startgewicht."
IN_THE_FUTURE = "Der Beginn darf nicht in der Zukunft liegen."


class Curve(BaseModel):
    ts: list[int]
    grams: list[float]

    @classmethod
    def of(cls, weights: list[Weight]) -> "Curve":
        return cls(ts=[w.ts for w in weights], grams=[round(w.grams, 1) for w in weights])


class GoalOut(BaseModel):
    number: int
    """The scale, from 1."""
    start_at: int
    """When the piece was hung up."""
    start_g: float
    target_g: float
    state: weight_goals.State
    """``forecast``: the target is reached at about ``expected_at``. ``early``: the first
    forecast comes at ``forecast_from``. ``slow``: no date, the weight does not go down, or
    so slowly that it takes more than a year. ``reached``: since ``reached_at``.
    ``changed``: the weight jumped at ``changed_at``, something else hangs there now.
    ``empty``: nothing hangs there. ``no_weight``: the scale does not measure."""
    weight_g: float | None
    """The median of the last hour with a weight."""
    last_day_g: float | None
    """The change over the last 24 hours, negative when it got lighter."""
    forecast_from: int | None
    expected_at: int | None
    earliest_at: int | None
    latest_at: int | None
    """Four of five times it is reached between ``earliest_at`` and ``latest_at``."""
    reached_at: int | None
    changed_at: int | None
    changed_from_g: float | None
    changed_to_g: float | None
    history: Curve
    """The weights since the start, thinned out."""
    forecast: Curve
    """From now to the target; empty unless ``state`` is ``forecast``."""

    @classmethod
    def of(cls, number: int, goal: WeightGoal, outlook: Outlook) -> "GoalOut":
        return cls(
            number=number,
            start_at=goal.start_at,
            start_g=goal.start_g,
            target_g=goal.target_g,
            state=outlook.state,
            weight_g=outlook.weight_g,
            last_day_g=outlook.last_day_g,
            forecast_from=outlook.forecast_from,
            expected_at=outlook.expected_at,
            earliest_at=outlook.earliest_at,
            latest_at=outlook.latest_at,
            reached_at=outlook.reached_at,
            changed_at=outlook.changed_at,
            changed_from_g=outlook.changed_from_g,
            changed_to_g=outlook.changed_to_g,
            history=Curve.of(outlook.history),
            forecast=Curve.of(outlook.forecast),
        )


class StartOut(BaseModel):
    start_at: int | None
    """Since when the piece hangs there; ``null``: nothing hangs there."""
    start_g: float | None


class GoalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_at: int = Field(ge=0)
    start_g: float = Field(gt=0, le=MAX_WEIGHT_G)
    target_g: float = Field(ge=EMPTY_SCALE_G, le=MAX_WEIGHT_G)


Number = Annotated[int, Path(ge=1, le=2, description="Waage 1 oder 2")]
NO_SCALE: dict[int | str, dict[str, str]] = {409: {"description": "Die Waage gibt es nicht."}}


async def _current(cabinet: Cabinet) -> list[GoalOut]:
    outlooks = await cabinet.goals.outlooks(len(cabinet.core.hardware.scales))
    return [GoalOut.of(number, goal, outlook) for number, (goal, outlook) in outlooks.items()]


async def _store(cabinet: Cabinet, number: int, goal: WeightGoal | None) -> list[GoalOut]:
    try:
        await cabinet.set_weight_goal(number, goal)
    except NotPossibleError as exc:
        raise problem(status.HTTP_409_CONFLICT, str(exc)) from None
    return await _current(cabinet)


@router.get(
    "",
    summary="Zielgewichte und wann sie voraussichtlich erreicht sind",
    description=(
        "Nur Waagen mit einem Zielgewicht. Der Dienst rechnet höchstens alle zehn Minuten neu."
    ),
)
async def get_goals(cabinet: CabinetDep) -> list[GoalOut]:
    return await _current(cabinet)


@router.get(
    "/{number}/start",
    summary="Seit wann das Stück auf der Waage hängt und was es da wog",
    description="Aus dem Gewichtsverlauf erkannt, als Vorschlag für den Anfang.",
)
async def get_start(number: Number, cabinet: CabinetDep) -> StartOut:
    weights = cabinet.core.status.weights
    if number > len(cabinet.core.hardware.scales):
        return StartOut(start_at=None, start_g=None)
    live = weights[number - 1] if number <= len(weights) else None
    first = await cabinet.goals.hanging(number, live)
    if first is None:
        return StartOut(start_at=None, start_g=None)
    return StartOut(start_at=first.ts, start_g=round(first.grams, 1))


@router.put("/{number}", summary="Zielgewicht einer Waage eintragen", responses=NO_SCALE)
async def set_goal(number: Number, body: GoalIn, cabinet: CabinetDep) -> list[GoalOut]:
    if body.target_g >= body.start_g:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, NOT_LIGHTER)
    if body.start_at > cabinet.wall_clock() + 60:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, IN_THE_FUTURE)
    return await _store(cabinet, number, WeightGoal(body.start_at, body.start_g, body.target_g))


@router.delete("/{number}", summary="Zielgewicht einer Waage entfernen", responses=NO_SCALE)
async def remove_goal(number: Number, cabinet: CabinetDep) -> list[GoalOut]:
    return await _store(cabinet, number, None)
