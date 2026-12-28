"""Request and response models of the workout plans API."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agents.workout.schemas import (
    EXERCISES_MAX,
    LOAD_MAX,
    LOAD_MIN,
    REPS_MAX,
    REPS_MIN,
    SECONDS_MAX,
    SECONDS_MIN,
    TITLE_MAX,
    ExerciseDraft,
)
from app.models.workout import WorkoutExercise, WorkoutPlan

TRACKER_PREFIX = "/w/"
SETS_LOGGED_MAX = 50


def field_error(loc: tuple[str | int, ...], msg: str, kind: str) -> dict[str, Any]:
    """A validation error in the shape FastAPI uses, for checks done in the service."""
    return {"loc": loc, "msg": msg, "type": kind}


def tracker_link(token: str) -> str:
    """The plan's anonymous tracker path; the token is the only credential."""
    return f"{TRACKER_PREFIX}{token}"


def load_decimal(value: float | None) -> Decimal | None:
    """A load as stored: `None` means no added load, never 0 by default."""
    return None if value is None else Decimal(str(value))


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SavedPlanIn(StrictModel):
    """The plan the user confirmed: the draft limits apply, every required value filled."""

    title: str = Field(min_length=1, max_length=TITLE_MAX)
    exercises: list[ExerciseDraft] = Field(min_length=1, max_length=EXERCISES_MAX)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("title must not be blank")
        return stripped


class SavePlanIn(StrictModel):
    draft_run_id: uuid.UUID
    plan: SavedPlanIn


class SetIn(StrictModel):
    """One logged set: the draft limits apply, the kind decides whether reps or seconds are used."""

    exercise_id: uuid.UUID
    set_no: int = Field(ge=1, le=SETS_LOGGED_MAX)
    reps: int | None = Field(default=None, ge=REPS_MIN, le=REPS_MAX)
    seconds: int | None = Field(default=None, ge=SECONDS_MIN, le=SECONDS_MAX)
    load_kg: float | None = Field(default=None, ge=LOAD_MIN, le=LOAD_MAX)


def _saved_exercise(row: WorkoutExercise) -> ExerciseDraft:
    return ExerciseDraft(
        name=row.name,
        notes=row.notes,
        kind="time" if row.kind == "time" else "reps",
        sets=row.sets,
        reps_min=row.reps_min,
        reps_max=row.reps_max,
        seconds=row.seconds,
        load_kg=None if row.load_kg is None else float(row.load_kg),
        rest_s=row.rest_s,
    )


class PlanOut(BaseModel):
    id: uuid.UUID
    title: str
    link: str
    source_run_id: uuid.UUID
    exercise_count: int
    # The values as saved, so a saved draft card shows them and not the draft's.
    exercises: list[ExerciseDraft]
    created_at: datetime
    last_session_at: datetime | None = None
    session_count: int = 0

    @classmethod
    def of(
        cls,
        plan: WorkoutPlan,
        *,
        last_session_at: datetime | None = None,
        session_count: int = 0,
    ) -> "PlanOut":
        return cls(
            id=plan.id,
            title=plan.title,
            link=tracker_link(plan.token),
            source_run_id=plan.source_run_id,
            exercise_count=len(plan.exercises),
            exercises=[_saved_exercise(row) for row in plan.exercises],
            created_at=plan.created_at,
            last_session_at=last_session_at,
            session_count=session_count,
        )


class DraftOut(BaseModel):
    """A succeeded workout draft run not saved yet; it opens its conversation."""

    run_id: uuid.UUID
    conversation_id: uuid.UUID
    title: str
    created_at: datetime


class WorkoutListOut(BaseModel):
    plans: list[PlanOut]
    drafts: list[DraftOut]


class SavedStateOut(BaseModel):
    """Whether the draft run already has a plan, so the card can show "Saved"."""

    saved: bool
    plan: PlanOut | None


class PublicSetOut(BaseModel):
    """A logged set as the tracker shows it: nothing but the numbers."""

    set_no: int
    reps: int | None = None
    seconds: int | None = None
    load_kg: float | None = None


class PublicExerciseOut(BaseModel):
    id: uuid.UUID
    name: str
    notes: str | None
    kind: str
    sets: int | None
    reps_min: int | None
    reps_max: int | None
    seconds: int | None
    load_kg: float | None
    rest_s: int | None
    logged: list[PublicSetOut]
    next: PublicSetOut
    last_time: PublicSetOut | None


class PublicSessionOut(BaseModel):
    started_at: datetime


class PublicStateOut(BaseModel):
    """Everything the tracker may see of one plan: no owner, no other plan, no past sessions."""

    title: str
    exercises: list[PublicExerciseOut]
    session: PublicSessionOut | None


class SeriesPointOut(BaseModel):
    """One session of an exercise's load progression: the heaviest added load of that session."""

    at: datetime
    load_kg: float


class ExerciseSeriesOut(BaseModel):
    name_key: str
    name: str
    points: list[SeriesPointOut]


class BestLoadOut(BaseModel):
    load_kg: float
    reps: int | None = None
    seconds: int | None = None
    at: datetime


class OneRepMaxOut(BaseModel):
    load_kg: float
    reps: int
    value_kg: float
    at: datetime


class LongestTimeOut(BaseModel):
    seconds: int
    at: datetime


class RecordOut(BaseModel):
    """An exercise's bests; each is null when the exercise has no set that earns it."""

    name_key: str
    name: str
    kind: str
    best_load: BestLoadOut | None = None
    estimated_1rm: OneRepMaxOut | None = None
    longest_time: LongestTimeOut | None = None


class WeekOut(BaseModel):
    week_start: date
    sessions: int


class SessionAdherenceOut(BaseModel):
    """Planned versus done for one completed session."""

    session_id: uuid.UUID
    plan_title: str
    at: datetime
    planned_sets: int
    logged_sets: int
    below_target: int


class InsightsOut(BaseModel):
    """Everything the insights page shows: computed per request, never stored."""

    series: list[ExerciseSeriesOut]
    records: list[RecordOut]
    weeks: list[WeekOut]
    sessions: list[SessionAdherenceOut]
