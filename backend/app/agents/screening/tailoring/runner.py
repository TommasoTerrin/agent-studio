"""Runs one tailoring call and maps failures through the shared error mapping."""

import asyncio
import time
from dataclasses import dataclass

from pydantic_ai.usage import UsageLimits

from app.agents.model_factory import BuiltModel
from app.agents.run_errors import mapped_run_errors
from app.agents.screening.tailoring.agent import TailorDeps, tailor_agent_for
from app.agents.screening.tailoring.schemas import TailorOutput

REQUEST_LIMIT = 4


@dataclass(frozen=True, slots=True)
class TailorRun:
    output: TailorOutput
    usage: dict[str, int]
    duration_ms: int


async def propose(
    prompt: str,
    deps: TailorDeps,
    built: BuiltModel,
    timeout_seconds: float,
) -> TailorRun:
    """Run one tailoring call under the timeout and the request limit."""
    started = time.monotonic()
    with mapped_run_errors(
        timeout_message="The tailoring timed out.",
        invalid_message="The model did not produce a valid summary proposal.",
    ):
        async with asyncio.timeout(timeout_seconds):
            result = await tailor_agent_for(built.output_mode).run(
                prompt,
                model=built.model,
                model_settings=built.settings,
                deps=deps,
                usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
            )
    usage = result.usage
    return TailorRun(
        output=result.output,
        usage={
            "input_tokens": usage.input_tokens or 0,
            "output_tokens": usage.output_tokens or 0,
            "requests": usage.requests or 0,
        },
        duration_ms=int((time.monotonic() - started) * 1000),
    )
