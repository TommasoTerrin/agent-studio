"""Input and output limits of the workout agent (spec `workout-drafting`)."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.agents.workout.schemas import (
    DraftInput,
    ExerciseDraft,
    WorkoutDraft,
    WorkoutModelOutput,
    workout_input_model,
)

pytestmark = pytest.mark.unit

INPUT_MODEL = workout_input_model()


def draft_dict(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": "Push day",
        "exercises": [{"name": "Bench press", "kind": "reps"}],
    }
    payload.update(overrides)
    return payload


def exercise(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": "Bench press", "kind": "reps"}
    payload.update(overrides)
    return payload


# ---- draft input ---------------------------------------------------------


def test_input_defaults_to_the_draft_kind() -> None:
    parsed = INPUT_MODEL.model_validate({"description": "Bench press 4x8 at 60 kg"})
    assert isinstance(parsed.root, DraftInput)
    assert parsed.root.kind == "draft"
    assert parsed.root.description == "Bench press 4x8 at 60 kg"


def test_input_rejects_unknown_kind() -> None:
    with pytest.raises(ValidationError) as exc:
        INPUT_MODEL.model_validate({"kind": "other", "description": "Bench press 4x8"})
    assert exc.value.errors()[0]["type"] == "union_tag_invalid"


def test_input_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        INPUT_MODEL.model_validate({"description": "Bench press 4x8", "extra": True})


def test_input_description_length_bounds() -> None:
    assert INPUT_MODEL.model_validate({"description": "x"}).root.description == "x"
    longest = "x" * 4000
    assert INPUT_MODEL.model_validate({"description": longest}).root.description == longest


@pytest.mark.parametrize("description", ["", "   ", "\n\t", "x" * 4001])
def test_input_rejects_empty_blank_and_too_long_descriptions(description: str) -> None:
    with pytest.raises(ValidationError):
        INPUT_MODEL.model_validate({"description": description})


# ---- draft content limits -------------------------------------------------


def test_minimal_draft_is_valid_with_every_value_empty() -> None:
    draft = WorkoutDraft.model_validate(draft_dict())
    exercise_out = draft.exercises[0]
    assert draft.title == "Push day"
    assert draft.remarks == []
    assert exercise_out.kind == "reps"
    assert exercise_out.sets is None
    assert exercise_out.reps_min is None
    assert exercise_out.reps_max is None
    assert exercise_out.seconds is None
    assert exercise_out.load_kg is None
    assert exercise_out.rest_s is None
    assert exercise_out.notes is None


def test_full_draft_round_trips() -> None:
    draft = WorkoutDraft.model_validate(
        draft_dict(
            exercises=[
                exercise(
                    name="Squat",
                    notes="paused",
                    kind="reps",
                    sets=3,
                    reps_min=8,
                    reps_max=10,
                    load_kg=80.5,
                    rest_s=120,
                ),
                exercise(name="Plank", kind="time", sets=3, seconds=45),
            ],
            remarks=["Supersets were not represented."],
        )
    )
    squat, plank = draft.exercises
    assert (squat.sets, squat.reps_min, squat.reps_max, squat.load_kg, squat.rest_s) == (
        3,
        8,
        10,
        80.5,
        120,
    )
    assert (plank.kind, plank.sets, plank.seconds) == ("time", 3, 45)
    assert draft.model_dump()["remarks"] == ["Supersets were not represented."]


@pytest.mark.parametrize("title", ["", "  ", "t" * 81])
def test_title_limits(title: str) -> None:
    with pytest.raises(ValidationError):
        WorkoutDraft.model_validate(draft_dict(title=title))
    assert WorkoutDraft.model_validate(draft_dict(title="t" * 80)).title == "t" * 80


def test_exercise_count_bounds() -> None:
    with pytest.raises(ValidationError):
        WorkoutDraft.model_validate(draft_dict(exercises=[]))
    with pytest.raises(ValidationError):
        WorkoutDraft.model_validate(
            draft_dict(exercises=[exercise(name=f"E{n}") for n in range(21)])
        )
    twenty = WorkoutDraft.model_validate(
        draft_dict(exercises=[exercise(name=f"E{n}") for n in range(20)])
    )
    assert len(twenty.exercises) == 20


@pytest.mark.parametrize("name", ["", "   ", "n" * 61])
def test_exercise_name_limits(name: str) -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(name=name))
    assert ExerciseDraft.model_validate(exercise(name="n" * 60)).name == "n" * 60


def test_notes_limit_and_blank_notes_become_none() -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(notes="n" * 301))
    assert ExerciseDraft.model_validate(exercise(notes="n" * 300)).notes == "n" * 300
    assert ExerciseDraft.model_validate(exercise(notes="   ")).notes is None


def test_kind_must_be_reps_or_time() -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(kind="distance"))


@pytest.mark.parametrize("sets", [0, 21])
def test_sets_range(sets: int) -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(sets=sets))
    for valid in (1, 20):
        assert ExerciseDraft.model_validate(exercise(sets=valid)).sets == valid


@pytest.mark.parametrize("field", ["reps_min", "reps_max"])
@pytest.mark.parametrize("value", [0, 101])
def test_reps_bounds(field: str, value: int) -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(**{field: value}))
    for valid in (1, 100):
        assert getattr(ExerciseDraft.model_validate(exercise(**{field: valid})), field) == valid


def test_reps_max_must_not_be_below_reps_min() -> None:
    assert ExerciseDraft.model_validate(exercise(reps_min=8, reps_max=8)).reps_max == 8
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(reps_min=10, reps_max=8))
    # A range with only one end is still a valid draft: the other end is simply missing.
    assert ExerciseDraft.model_validate(exercise(reps_min=8)).reps_max is None


@pytest.mark.parametrize("seconds", [0, 3601])
def test_seconds_bounds(seconds: int) -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(kind="time", seconds=seconds))
    for valid in (1, 3600):
        assert ExerciseDraft.model_validate(exercise(kind="time", seconds=valid)).seconds == valid


@pytest.mark.parametrize("load_kg", [-0.01, 500.01])
def test_load_bounds(load_kg: float) -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(load_kg=load_kg))
    for valid in (0, 500, 62.5):
        assert ExerciseDraft.model_validate(exercise(load_kg=valid)).load_kg == valid


@pytest.mark.parametrize("rest_s", [-1, 901])
def test_rest_bounds(rest_s: int) -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(rest_s=rest_s))
    for valid in (0, 900):
        assert ExerciseDraft.model_validate(exercise(rest_s=valid)).rest_s == valid


def test_reps_and_seconds_do_not_mix() -> None:
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(kind="time", reps_min=5))
    with pytest.raises(ValidationError):
        ExerciseDraft.model_validate(exercise(kind="reps", seconds=45))


def test_remarks_are_short_strings() -> None:
    with pytest.raises(ValidationError):
        WorkoutDraft.model_validate(draft_dict(remarks=["r" * 301]))
    assert WorkoutDraft.model_validate(draft_dict(remarks=["r" * 300, "ok"])).remarks


# ---- model output ---------------------------------------------------------


def test_not_a_workout_output_is_valid_with_no_content() -> None:
    output = WorkoutModelOutput.model_validate({"is_workout": False})
    assert output.is_workout is False
    assert output.title == ""
    assert output.exercises == []


def test_draft_output_converts_to_a_draft() -> None:
    output = WorkoutModelOutput.model_validate({"is_workout": True, **draft_dict()})
    assert output.to_draft() == WorkoutDraft.model_validate(draft_dict())


def test_draft_output_without_content_converts_to_nothing() -> None:
    with pytest.raises(ValidationError):
        WorkoutModelOutput.model_validate({"is_workout": True}).to_draft()


def test_model_output_limits_match_the_draft() -> None:
    with pytest.raises(ValidationError):
        WorkoutModelOutput.model_validate({"is_workout": True, "title": "t" * 81})
    with pytest.raises(ValidationError):
        WorkoutModelOutput.model_validate({"is_workout": True, "exercises": [exercise(sets=21)]})
    with pytest.raises(ValidationError):
        WorkoutModelOutput.model_validate(
            {"is_workout": True, "exercises": [exercise(name=f"E{n}") for n in range(21)]}
        )
