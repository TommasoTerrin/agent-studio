"""The Workout agent wired into the registry: a description -> a structured draft plan."""

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from pydantic import BaseModel, RootModel, ValidationError

from app.agents.model_factory import build_model
from app.agents.registry import (
    AgentEvent,
    AgentExecutionError,
    AgentResult,
    AgentRunContext,
    DataPart,
    SourceRun,
)
from app.agents.workout.missing import compute_missing
from app.agents.workout.offline import make_test_draft
from app.agents.workout.runner import draft_workout
from app.agents.workout.schemas import DraftInput, workout_input_model
from app.core.settings import Settings

AGENT_ID = "workout"
TITLE_PREFIX = "Workout"
TITLE_LINE_MAX = 60


class WorkoutAgent:
    id = AGENT_ID
    name = "Workout"
    description = (
        "Turns a free-text workout description into a structured draft plan, flagging the values "
        "it could not read instead of inventing them."
    )
    cost_unit_size = 1

    def __init__(self, settings: Settings) -> None:
        self.credit_cost = settings.credits_workout_draft_cost
        self.input_model = workout_input_model()

    @property
    def action_costs(self) -> Mapping[str, int]:
        return {}

    def credit_cost_for(self, input: BaseModel) -> int:
        return self.credit_cost

    def source_run_id(self, input: BaseModel) -> UUID | None:
        return None

    def check_source(self, input: BaseModel, source: SourceRun) -> None:
        """A draft references no earlier run: there is nothing to check."""
        return None

    def check_input(self, input: BaseModel) -> None:
        """No input-level rule beyond validation for draft inputs."""
        return None

    def requires_admin(self, input: BaseModel) -> bool:
        return False

    def conversation_title(self, input: BaseModel) -> str:
        line = _first_line(_unwrap(input).description)
        return f"{TITLE_PREFIX} · {line}" if line else TITLE_PREFIX

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        member = _unwrap(input)
        settings = ctx.settings
        built = build_model(settings, make_test_draft)
        run = await draft_workout(member, built, settings.agent_timeout_seconds)
        if not run.output.is_workout:
            raise AgentExecutionError("not_a_workout", "The text does not describe a workout.")
        try:
            draft = run.output.to_draft()
        except ValidationError as exc:
            raise AgentExecutionError(
                "agent_output_invalid", "The model did not produce a valid workout draft."
            ) from exc
        missing = compute_missing(draft)
        summary = (
            f"Draft ready with {len(missing)} missing value" + ("" if len(missing) == 1 else "s")
            if missing
            else "Draft ready."
        ) + " Review it below and save the plan."
        await ctx.emit(AgentEvent("progress", {"summary": summary}))
        return AgentResult(
            output=draft,
            model_name=settings.agent_model,
            usage={**run.usage, "duration_ms": run.duration_ms},
            summary=summary,
            parts=[
                DataPart(
                    "workout-draft",
                    {
                        "run_id": ctx.run_id,
                        "draft": draft.model_dump(mode="json"),
                        "missing": [item.model_dump() for item in missing],
                        "remarks": draft.remarks,
                    },
                )
            ],
        )


def _unwrap(input: BaseModel) -> DraftInput:
    """The validated member of the agent input union (accepts the RootModel or the member)."""
    member: object = cast(RootModel[object], input).root if isinstance(input, RootModel) else input
    if isinstance(member, DraftInput):
        return member
    raise TypeError(f"unknown agent input: {type(member).__name__}")


def _first_line(description: str) -> str:
    for line in description.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:TITLE_LINE_MAX]
    return ""
