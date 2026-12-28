"""Missing-value detection and exercise name normalization for workout drafts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agents.workout.schemas import WorkoutDraft

MissingField = Literal["sets", "reps_min", "seconds"]


class MissingValue(BaseModel):
    """A required value the description did not state, named by exercise position and field."""

    model_config = ConfigDict(extra="forbid")

    exercise: int = Field(ge=0)
    field: MissingField


def name_key(value: str) -> str:
    """Normalized exercise name: casefold, trimmed, inner whitespace collapsed."""
    return " ".join(value.split()).casefold()


def compute_missing(draft: WorkoutDraft) -> list[MissingValue]:
    """The required values left empty, in exercise order; load is never required."""
    missing: list[MissingValue] = []
    for position, exercise in enumerate(draft.exercises):
        if exercise.sets is None:
            missing.append(MissingValue(exercise=position, field="sets"))
        if exercise.kind == "time":
            if exercise.seconds is None:
                missing.append(MissingValue(exercise=position, field="seconds"))
        elif exercise.reps_min is None:
            missing.append(MissingValue(exercise=position, field="reps_min"))
    return missing
