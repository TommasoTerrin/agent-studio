"""Validated inputs and outputs of the workout agent.

Every value of an exercise draft is nullable: what the description does not state stays empty.
The model never scores or invents; code checks the limits and lists what is missing.
"""

from typing import Annotated, Any, Literal, Self, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    RootModel,
    Tag,
    create_model,
    field_validator,
    model_validator,
)

DESCRIPTION_MIN = 1
DESCRIPTION_MAX = 4000
TITLE_MAX = 80
EXERCISES_MIN = 1
EXERCISES_MAX = 20
NAME_MAX = 60
NOTES_MAX = 300
SETS_MIN = 1
SETS_MAX = 20
REPS_MIN = 1
REPS_MAX = 100
SECONDS_MIN = 1
SECONDS_MAX = 3600
LOAD_MIN = 0
LOAD_MAX = 500
REST_MIN = 0
REST_MAX = 900
REMARKS_MAX = 10
REMARK_MAX = 300

KIND_TAGS: frozenset[str] = frozenset({"draft"})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftInput(_Strict):
    """The single input of a workout draft run: the free-text description."""

    kind: Literal["draft"] = "draft"
    description: str = Field(min_length=DESCRIPTION_MIN, max_length=DESCRIPTION_MAX)

    @field_validator("description")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("description must not be blank")
        return value


class ExerciseDraft(_Strict):
    """One exercise as drafted: unknown values stay `None`."""

    name: str = Field(min_length=1, max_length=NAME_MAX)
    notes: str | None = Field(default=None, max_length=NOTES_MAX)
    kind: Literal["reps", "time"]
    sets: int | None = Field(default=None, ge=SETS_MIN, le=SETS_MAX)
    reps_min: int | None = Field(default=None, ge=REPS_MIN, le=REPS_MAX)
    reps_max: int | None = Field(default=None, ge=REPS_MIN, le=REPS_MAX)
    seconds: int | None = Field(default=None, ge=SECONDS_MIN, le=SECONDS_MAX)
    load_kg: float | None = Field(default=None, ge=LOAD_MIN, le=LOAD_MAX)
    rest_s: int | None = Field(default=None, ge=REST_MIN, le=REST_MAX)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped

    @field_validator("notes")
    @classmethod
    def _blank_notes_are_absent(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (
            self.reps_min is not None
            and self.reps_max is not None
            and self.reps_max < self.reps_min
        ):
            raise ValueError("reps_max must not be below reps_min")
        if self.kind == "time" and (self.reps_min is not None or self.reps_max is not None):
            raise ValueError("a time exercise has seconds, not reps")
        if self.kind == "reps" and self.seconds is not None:
            raise ValueError("a reps exercise has reps, not seconds")
        return self


Remark = Annotated[str, Field(min_length=1, max_length=REMARK_MAX)]


class WorkoutDraft(_Strict):
    """The persisted output of a draft run: the validated draft plan."""

    title: str = Field(min_length=1, max_length=TITLE_MAX)
    exercises: list[ExerciseDraft] = Field(min_length=EXERCISES_MIN, max_length=EXERCISES_MAX)
    remarks: list[Remark] = Field(default_factory=list[Remark], max_length=REMARKS_MAX)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("title must not be blank")
        return stripped


class WorkoutModelOutput(_Strict):
    """What the model returns: a draft, or `is_workout = false` when the text is not a workout."""

    is_workout: bool
    title: str = Field(default="", max_length=TITLE_MAX)
    exercises: list[ExerciseDraft] = Field(
        default_factory=list[ExerciseDraft], max_length=EXERCISES_MAX
    )
    remarks: list[Remark] = Field(default_factory=list[Remark], max_length=REMARKS_MAX)

    def to_draft(self) -> WorkoutDraft:
        """The strict draft; raises `ValidationError` when required content is missing."""
        return WorkoutDraft(title=self.title, exercises=self.exercises, remarks=self.remarks)


def _kind(value: object) -> str:
    """Tag discriminator defaulting to `draft`, so inputs stored without `kind` still validate."""
    if isinstance(value, BaseModel):
        return str(getattr(value, "kind", "draft"))
    if isinstance(value, dict):
        payload = cast(dict[str, object], value)
        return str(payload.get("kind", "draft"))
    return "draft"


def workout_input_model() -> type[RootModel[Any]]:
    """The `draft` input as a RootModel union, so later kinds stay additive."""
    union = Annotated[Annotated[DraftInput, Tag("draft")], Discriminator(_kind)]
    model: Any = create_model("WorkoutInput", __base__=RootModel[union])
    return model
