"""Runs one workout draft call and maps failures to the stable error codes."""

import asyncio
import time
from dataclasses import dataclass

from pydantic_ai.usage import UsageLimits

from app.agents.model_factory import BuiltModel
from app.agents.run_errors import mapped_run_errors
from app.agents.workout.agent import draft_agent_for
from app.agents.workout.prompt import build_draft_prompt
from app.agents.workout.schemas import DraftInput, WorkoutModelOutput

REQUEST_LIMIT = 4


@dataclass(frozen=True, slots=True)
class DraftRun:
    output: WorkoutModelOutput
    usage: dict[str, int]
    duration_ms: int


async def draft_workout(
    draft_input: DraftInput,
    built: BuiltModel,
    timeout_seconds: float,
) -> DraftRun:
    """Run one draft call under the timeout and the request limit."""
    started = time.monotonic()
    with mapped_run_errors(
        timeout_message="The workout draft timed out.",
        invalid_message="The model did not produce a valid workout draft.",
    ):
        async with asyncio.timeout(timeout_seconds):
            result = await draft_agent_for(built.output_mode).run(
                build_draft_prompt(draft_input.description),
                model=built.model,
                model_settings=built.settings,
                usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
            )
    usage = result.usage
    return DraftRun(
        output=result.output,
        usage={
            "input_tokens": usage.input_tokens or 0,
            "output_tokens": usage.output_tokens or 0,
            "requests": usage.requests or 0,
        },
        duration_ms=int((time.monotonic() - started) * 1000),
    )
