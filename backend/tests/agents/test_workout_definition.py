"""The workout agent: contract, titles and the draft execution paths (no real model)."""

import json
from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents.model_factory import BuiltModel
from app.agents.registry import AgentExecutionError, AgentRunContext, DataPart
from app.agents.workout import definition
from app.agents.workout.definition import WorkoutAgent
from app.agents.workout.missing import compute_missing
from app.agents.workout.schemas import DraftInput, WorkoutDraft
from app.core.settings import Settings

pytestmark = pytest.mark.unit

DESCRIPTION = "Bench press 4x8 at 60 kg, pull-ups 3x max, plank 3x45s"


def draft_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "is_workout": True,
        "title": "Push day",
        "exercises": [
            {
                "name": "Bench press",
                "kind": "reps",
                "sets": 4,
                "reps_min": 8,
                "reps_max": 8,
                "load_kg": 60,
            },
            {"name": "Pull-ups", "kind": "reps"},
        ],
        "remarks": ["Supersets were not represented."],
    }
    payload.update(overrides)
    return payload


def answering(payload: dict[str, Any]) -> FunctionModel:
    """A FunctionModel that always returns `payload` as its structured output."""

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(json.dumps(payload))])

    return FunctionModel(respond)


def use_model(monkeypatch: pytest.MonkeyPatch, model: FunctionModel) -> None:
    def build(_settings: object, _offline: object = None) -> BuiltModel:
        return BuiltModel(model, None, "native")

    monkeypatch.setattr(definition, "build_model", build)


def validated(subject: WorkoutAgent, description: str = DESCRIPTION) -> DraftInput:
    parsed = subject.input_model.model_validate({"description": description})
    return parsed.root


def test_agent_contract(settings: Settings) -> None:
    subject = WorkoutAgent(settings.model_copy(update={"credits_workout_draft_cost": 3}))
    assert subject.id == "workout"
    assert subject.name == "Workout"
    assert subject.description
    assert subject.credit_cost == 3
    assert subject.cost_unit_size == 1
    assert dict(subject.action_costs) == {}
    assert subject.credit_cost_for(validated(subject)) == 3
    assert subject.source_run_id(validated(subject)) is None
    assert subject.requires_admin(validated(subject)) is False


def test_check_input_accepts_every_validated_description(settings: Settings) -> None:
    subject = WorkoutAgent(settings)
    subject.check_input(validated(subject))  # no rule beyond validation: must not raise


def test_credit_cost_defaults_to_the_setting(settings: Settings) -> None:
    assert WorkoutAgent(settings).credit_cost == 1


def test_input_model_bounds(settings: Settings) -> None:
    subject = WorkoutAgent(settings)
    with pytest.raises(ValidationError):
        subject.input_model.model_validate({"description": " "})
    with pytest.raises(ValidationError):
        subject.input_model.model_validate({"description": "x" * 4001})


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Push day: bench 4x8, dips 3x10", "Workout · Push day: bench 4x8, dips 3x10"),
        ("  Push day  \nbench 4x8", "Workout · Push day"),
        ("x" * 80, "Workout · " + "x" * 60),
        ("\n\nLeg day\nsquat 3x5", "Workout · Leg day"),
    ],
)
def test_conversation_title(settings: Settings, description: str, expected: str) -> None:
    subject = WorkoutAgent(settings)
    parsed = subject.input_model.model_validate({"description": description})
    assert subject.conversation_title(parsed) == expected


async def test_execute_returns_the_draft_and_its_part(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, answering(draft_payload()))
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-1", settings=settings)

    parsed = subject.input_model.model_validate({"description": DESCRIPTION})
    result = await subject.execute(parsed, ctx)

    assert isinstance(result.output, WorkoutDraft)
    assert result.artifact is None
    assert result.model_name == settings.agent_model
    assert "duration_ms" in result.usage
    assert result.summary
    draft = result.output
    assert draft.title == "Push day"
    assert draft.remarks == ["Supersets were not represented."]
    assert [part.name for part in result.parts] == ["workout-draft"]
    part: DataPart = result.parts[0]
    assert part.data["run_id"] == "run-1"
    assert part.data["draft"] == draft.model_dump(mode="json")
    assert part.data["remarks"] == draft.remarks
    assert [item["field"] for item in part.data["missing"]] == ["sets", "reps_min"]
    assert part.data["missing"] == [item.model_dump() for item in compute_missing(draft)]


async def test_execute_complete_draft_has_nothing_missing(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = draft_payload(
        exercises=[{"name": "Squat", "kind": "reps", "sets": 3, "reps_min": 8, "load_kg": 80}]
    )
    use_model(monkeypatch, answering(payload))
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-2", settings=settings)

    parsed = subject.input_model.model_validate({"description": DESCRIPTION})
    result = await subject.execute(parsed, ctx)

    assert result.parts[0].data["missing"] == []


async def test_execute_not_a_workout(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    use_model(monkeypatch, answering({"is_workout": False}))
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-3", settings=settings)

    with pytest.raises(AgentExecutionError) as exc:
        parsed = subject.input_model.model_validate({"description": DESCRIPTION})
        await subject.execute(parsed, ctx)
    assert exc.value.code == "not_a_workout"


async def test_execute_workout_output_without_content_is_invalid(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, answering({"is_workout": True, "title": "", "exercises": []}))
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-4", settings=settings)

    with pytest.raises(AgentExecutionError) as exc:
        parsed = subject.input_model.model_validate({"description": DESCRIPTION})
        await subject.execute(parsed, ctx)
    assert exc.value.code == "agent_output_invalid"


async def test_execute_invalid_output_outside_limits(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, answering(draft_payload(title="t" * 81)))
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-5", settings=settings)

    with pytest.raises(AgentExecutionError) as exc:
        parsed = subject.input_model.model_validate({"description": DESCRIPTION})
        await subject.execute(parsed, ctx)
    assert exc.value.code == "agent_output_invalid"


async def test_execute_invalid_output_exercise_outside_limits(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = draft_payload(
        exercises=[{"name": "Squat", "kind": "reps", "sets": 21, "reps_min": 8}]
    )
    use_model(monkeypatch, answering(payload))
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-6", settings=settings)

    with pytest.raises(AgentExecutionError) as exc:
        parsed = subject.input_model.model_validate({"description": DESCRIPTION})
        await subject.execute(parsed, ctx)
    assert exc.value.code == "agent_output_invalid"


async def test_execute_offline_model_drafts_the_description(settings: Settings) -> None:
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-7", settings=settings)

    parsed = subject.input_model.model_validate({"description": DESCRIPTION})
    result = await subject.execute(parsed, ctx)

    draft = result.output
    assert isinstance(draft, WorkoutDraft)
    assert draft.title == "Workout"
    bench, pullups, plank = draft.exercises
    assert (bench.name, bench.kind, bench.sets, bench.reps_min, bench.reps_max) == (
        "Bench press",
        "reps",
        4,
        8,
        8,
    )
    assert bench.load_kg == 60
    assert (pullups.name, pullups.sets, pullups.reps_min) == ("pull-ups", 3, None)
    assert (plank.name, plank.kind, plank.sets, plank.seconds) == ("plank", "time", 3, 45)
    assert [item.model_dump() for item in compute_missing(draft)] == [
        {"exercise": 1, "field": "reps_min"}
    ]


async def test_execute_offline_model_reads_a_title_and_a_range(settings: Settings) -> None:
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-8", settings=settings)
    description = "Push day: squat 3x8-10 at 80 kg, 2 minutes rest, dips 3x10"

    parsed = subject.input_model.model_validate({"description": description})
    result = await subject.execute(parsed, ctx)

    draft = result.output
    assert isinstance(draft, WorkoutDraft)
    assert draft.title == "Push day"
    squat, dips = draft.exercises
    assert (
        squat.name,
        squat.sets,
        squat.reps_min,
        squat.reps_max,
        squat.load_kg,
        squat.rest_s,
    ) == ("squat", 3, 8, 10, 80, 120)
    assert (dips.name, dips.sets, dips.reps_min) == ("dips", 3, 10)
    assert compute_missing(draft) == []


async def test_execute_offline_model_refuses_unrelated_text(settings: Settings) -> None:
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-9", settings=settings)

    with pytest.raises(AgentExecutionError) as exc:
        parsed = subject.input_model.model_validate({"description": "write me a poem about autumn"})
        await subject.execute(parsed, ctx)
    assert exc.value.code == "not_a_workout"


async def test_execute_offline_model_notes_ignored_parts(settings: Settings) -> None:
    subject = WorkoutAgent(settings)
    ctx = AgentRunContext(run_id="run-10", settings=settings)
    description = "squat 3x8, superset the last two exercises"

    parsed = subject.input_model.model_validate({"description": description})
    result = await subject.execute(parsed, ctx)

    draft = result.output
    assert isinstance(draft, WorkoutDraft)
    assert draft.remarks == ["Supersets were not represented."]
    assert [exercise.name for exercise in draft.exercises] == ["squat"]


def test_offline_model_reads_the_delimited_description() -> None:
    from app.agents.workout.offline import make_test_draft

    output = make_test_draft("<workout_description>\nplank 3x45s\n</workout_description>")
    assert output.is_workout is True
    assert output.exercises[0].seconds == 45
