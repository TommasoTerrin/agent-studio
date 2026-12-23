"""Request and response models of the workout plans API."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agents.workout.schemas import EXERCISES_MAX, TITLE_MAX, ExerciseDraft
from app.models.workout import WorkoutPlan

TRACKER_PREFIX = "/w/"


def tracker_link(token: str) -> str:
    """The plan's anonymous tracker path; the token is the only credential."""
    return f"{TRACKER_PREFIX}{token}"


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


class PlanOut(BaseModel):
    id: uuid.UUID
    title: str
    link: str
    source_run_id: uuid.UUID
    exercise_count: int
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
            created_at=plan.created_at,
            last_session_at=last_session_at,
            session_count=session_count,
        )


class WorkoutListOut(BaseModel):
    plans: list[PlanOut]
    drafts: list["DraftOut"]


class DraftOut(BaseModel):
    """A succeeded workout draft run not saved yet; it opens its conversation."""

    run_id: uuid.UUID
    conversation_id: uuid.UUID
    title: str
    created_at: datetime


class SavedStateOut(BaseModel):
    """Whether the draft run already has a plan, so the card can show "Saved"."""

    saved: bool
    plan: PlanOut | None
