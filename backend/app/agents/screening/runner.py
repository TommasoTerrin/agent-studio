"""Runs one screening call per posting, concurrently, and maps failures to stable error codes."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic_ai import UnexpectedModelBehavior
from pydantic_ai.exceptions import (
    AgentRunError,
    ContentFilterError,
    ModelAPIError,
    UsageLimitExceeded,
)
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from app.agents.registry import AgentEvent, AgentExecutionError
from app.agents.screening.agent import ScreeningDeps, screening_agent
from app.agents.screening.inputs import Posting, ScreeningInputBase
from app.agents.screening.prompt import build_posting_prompt
from app.agents.screening.schemas import GroundedPosting, PostingAnalysis
from app.agents.screening.scoring import ground_posting
from app.profile import EvidenceIndex, Profile

REQUEST_LIMIT = 4
MAX_CONCURRENCY = 3

Emit = Callable[[AgentEvent], Awaitable[None]]


async def _no_emit(_event: AgentEvent) -> None:
    return None


@dataclass(frozen=True, slots=True)
class ScreeningRun:
    postings: list[GroundedPosting]  # input order
    usage: dict[str, int]
    duration_ms: int


async def analyse_postings(
    input: ScreeningInputBase,
    profile: Profile,
    index: EvidenceIndex,
    model: Model | str,
    model_settings: ModelSettings | None,
    timeout_seconds: float,
    emit: Emit = _no_emit,
) -> ScreeningRun:
    started = time.monotonic()
    semaphore = asyncio.Semaphore(MAX_CONCURRENCY)
    grounded: dict[int, GroundedPosting] = {}
    progress_lines: list[str] = []
    totals = {"input_tokens": 0, "output_tokens": 0, "requests": 0}
    failures: dict[int, BaseException] = {}

    async def analyse(position: int, posting: Posting) -> None:
        try:
            async with semaphore:
                result = await _run_one(
                    build_posting_prompt(profile, input.context, posting.text),
                    model,
                    model_settings,
                    index,
                )
            grounded_posting = ground_posting(position + 1, posting, result.output, index, profile)
            grounded[position] = grounded_posting
            progress_lines.append(
                f"Analysed {grounded_posting.name}: {grounded_posting.score}/100\n\n"
            )
            usage = result.usage
            totals["input_tokens"] += usage.input_tokens or 0
            totals["output_tokens"] += usage.output_tokens or 0
            totals["requests"] += usage.requests or 0
            await emit(AgentEvent("progress", {"summary": "".join(progress_lines)}))
        except Exception as exc:
            failures[position] = exc
            raise

    try:
        async with asyncio.timeout(timeout_seconds):
            async with asyncio.TaskGroup() as group:
                for position, posting in enumerate(input.postings):
                    group.create_task(analyse(position, posting))
    except TimeoutError as exc:
        raise AgentExecutionError("agent_timeout", "The screening timed out.") from exc
    except BaseExceptionGroup:
        raise _lowest_failure(failures) from None

    duration_ms = int((time.monotonic() - started) * 1000)
    return ScreeningRun(
        postings=[grounded[position] for position in range(len(input.postings))],
        usage=totals,
        duration_ms=duration_ms,
    )


async def _run_one(
    prompt: str,
    model: Model | str,
    model_settings: ModelSettings | None,
    index: EvidenceIndex,
) -> AgentRunResult[PostingAnalysis]:
    try:
        return await screening_agent.run(
            prompt,
            model=model,
            model_settings=model_settings,
            deps=ScreeningDeps(index),
            usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
        )
    except TimeoutError as exc:
        raise AgentExecutionError("agent_timeout", "The screening timed out.") from exc
    except ContentFilterError as exc:
        raise AgentExecutionError("agent_refused", "The model refused the request.") from exc
    except ModelAPIError as exc:
        raise AgentExecutionError(
            "agent_provider_error", "The model provider returned an error."
        ) from exc
    except (UnexpectedModelBehavior, UsageLimitExceeded) as exc:
        raise AgentExecutionError(
            "agent_output_invalid", "The model did not produce a valid screening analysis."
        ) from exc
    except AgentRunError as exc:  # any other run failure (e.g. concurrency limit)
        raise AgentExecutionError(
            "agent_provider_error", "The model provider returned an error."
        ) from exc


def _lowest_failure(failures: dict[int, BaseException]) -> BaseException:
    agent_errors = [
        (position, exc)
        for position, exc in failures.items()
        if isinstance(exc, AgentExecutionError)
    ]
    if agent_errors:
        return min(agent_errors, key=lambda item: item[0])[1]
    return failures[min(failures)]
