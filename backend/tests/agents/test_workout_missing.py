"""Missing values and name normalization of workout drafts (pure functions)."""

import pytest

from app.agents.workout.missing import compute_missing, name_key
from app.agents.workout.schemas import WorkoutDraft

pytestmark = pytest.mark.unit


def draft(*exercises: dict[str, object]) -> WorkoutDraft:
    return WorkoutDraft.model_validate({"title": "Day", "exercises": list(exercises)})


def test_complete_reps_exercise_has_nothing_missing() -> None:
    parsed = draft({"name": "Bench press", "kind": "reps", "sets": 4, "reps_min": 8, "load_kg": 60})
    assert compute_missing(parsed) == []


def test_reps_without_sets_and_reps_lists_both() -> None:
    missing = compute_missing(draft({"name": "Pull-ups", "kind": "reps"}))
    assert [(item.exercise, item.field) for item in missing] == [
        (0, "sets"),
        (0, "reps_min"),
    ]


def test_reps_missing_only_sets() -> None:
    missing = compute_missing(draft({"name": "Dip", "kind": "reps", "reps_min": 8}))
    assert [(item.exercise, item.field) for item in missing] == [(0, "sets")]


def test_reps_missing_only_reps() -> None:
    missing = compute_missing(draft({"name": "Dip", "kind": "reps", "sets": 3}))
    assert [(item.exercise, item.field) for item in missing] == [(0, "reps_min")]


def test_time_exercise_requires_sets_and_seconds() -> None:
    missing = compute_missing(draft({"name": "Plank", "kind": "time"}))
    assert [(item.exercise, item.field) for item in missing] == [
        (0, "sets"),
        (0, "seconds"),
    ]
    assert compute_missing(draft({"name": "Plank", "kind": "time", "sets": 3, "seconds": 45})) == []


def test_load_is_never_missing() -> None:
    missing = compute_missing(
        draft({"name": "Push-ups", "kind": "reps", "sets": 3, "reps_min": 15})
    )
    assert missing == []


def test_reps_max_and_rest_are_optional() -> None:
    missing = compute_missing(draft({"name": "Squat", "kind": "reps", "sets": 3, "reps_min": 8}))
    assert missing == []


def test_missing_values_are_in_exercise_order() -> None:
    parsed = draft(
        {"name": "Bench press", "kind": "reps", "sets": 4, "reps_min": 8},
        {"name": "Plank", "kind": "time", "seconds": 45},
        {"name": "Pull-ups", "kind": "reps"},
    )
    assert [(item.exercise, item.field) for item in compute_missing(parsed)] == [
        (1, "sets"),
        (2, "sets"),
        (2, "reps_min"),
    ]


def test_missing_values_serialize_to_json() -> None:
    missing = compute_missing(draft({"name": "Pull-ups", "kind": "reps"}))
    assert [item.model_dump() for item in missing] == [
        {"exercise": 0, "field": "sets"},
        {"exercise": 0, "field": "reps_min"},
    ]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Bench Press", "bench press"),
        ("bench  press", "Bench Press"),
        ("  bench\tpress  ", "bench press"),
        ("Straße", "STRASSE"),
        ("Pull-ups", "pull-ups"),
    ],
)
def test_name_key_normalizes_casefold_and_whitespace(left: str, right: str) -> None:
    assert name_key(left) == name_key(right)


def test_name_key_keeps_different_exercises_apart() -> None:
    assert name_key("Bench press") != name_key("Bench dips")
