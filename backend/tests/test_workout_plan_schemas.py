"""The plan and set request models keep the draft limits (spec workout-plans, workout-tracking)."""

import uuid

import pytest
from pydantic import ValidationError

from app.modules.workouts.schemas import SavedPlanIn, SetIn, tracker_link

pytestmark = pytest.mark.unit

EXERCISE = {"name": "Bench press", "kind": "reps", "sets": 4, "reps_min": 8, "load_kg": 60}


def test_saved_plan_trims_the_title_and_requires_exercises() -> None:
    plan = SavedPlanIn.model_validate({"title": "  Push day  ", "exercises": [EXERCISE]})
    assert plan.title == "Push day"
    with pytest.raises(ValidationError):
        SavedPlanIn.model_validate({"title": "   ", "exercises": [EXERCISE]})
    with pytest.raises(ValidationError):
        SavedPlanIn.model_validate({"title": "Push day", "exercises": []})
    with pytest.raises(ValidationError):
        SavedPlanIn.model_validate({"title": "x" * 81, "exercises": [EXERCISE]})
    with pytest.raises(ValidationError):
        SavedPlanIn.model_validate(
            {"title": "Push day", "exercises": [EXERCISE], "remarks": ["extra"]}
        )


def test_saved_plan_accepts_empty_values_for_the_service_to_reject() -> None:
    """The model keeps the draft limits; the missing-value check is the service's."""
    plan = SavedPlanIn.model_validate(
        {"title": "Push day", "exercises": [{"name": "Pull-ups", "kind": "reps"}]}
    )
    assert plan.exercises[0].sets is None
    assert plan.exercises[0].reps_min is None


def test_saved_plan_rejects_out_of_limits_values() -> None:
    for bad in (
        {**EXERCISE, "sets": 21},
        {**EXERCISE, "reps_min": 101},
        {**EXERCISE, "reps_max": 7},
        {**EXERCISE, "load_kg": 500.5},
        {**EXERCISE, "rest_s": 901},
        {**EXERCISE, "notes": "x" * 301},
        {**EXERCISE, "name": "x" * 61},
    ):
        with pytest.raises(ValidationError):
            SavedPlanIn.model_validate({"title": "Push day", "exercises": [bad]})


def test_set_input_accepts_the_limits() -> None:
    exercise_id = uuid.uuid4()
    assert (
        SetIn.model_validate(
            {"exercise_id": str(exercise_id), "set_no": 1, "reps": 100, "load_kg": 500}
        ).reps
        == 100
    )
    assert (
        SetIn.model_validate(
            {"exercise_id": str(exercise_id), "set_no": 50, "seconds": 3600}
        ).seconds
        == 3600
    )
    assert (
        SetIn.model_validate(
            {"exercise_id": str(exercise_id), "set_no": 1, "reps": 1, "load_kg": 0}
        ).load_kg
        == 0
    )


def test_set_input_rejects_out_of_limits_values() -> None:
    exercise_id = str(uuid.uuid4())
    for bad in (
        {"set_no": 0, "reps": 8},
        {"set_no": 51, "reps": 8},
        {"set_no": 1, "reps": 0},
        {"set_no": 1, "reps": 101},
        {"set_no": 1, "seconds": 0},
        {"set_no": 1, "seconds": 3601},
        {"set_no": 1, "reps": 8, "load_kg": 500.5},
        {"set_no": 1, "reps": 8, "load_kg": -0.5},
        {"set_no": 1, "reps": 8, "extra": True},
        {"reps": 8},
    ):
        with pytest.raises(ValidationError):
            SetIn.model_validate({"exercise_id": exercise_id, **bad})


def test_tracker_link_hides_everything_but_the_token() -> None:
    assert tracker_link("abc") == "/w/abc"
