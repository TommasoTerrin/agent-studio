"""Runs the prospect agent with limits and maps failures to stable error codes."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import ValidationError
from pydantic_ai import Agent, ModelRetry, UnexpectedModelBehavior
from pydantic_ai.exceptions import (
    AgentRunError,
    ContentFilterError,
    ModelAPIError,
    UsageLimitExceeded,
)
from pydantic_ai.models import Model
from pydantic_ai.result import AgentStream
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from app.agents.prospect.agent import ProspectDeps, prospect_agent
from app.agents.prospect.profile import CandidateProfile, EvidenceIndex
from app.agents.prospect.prompt import build_user_prompt
from app.agents.prospect.schemas import ProspectBrief, ProspectReport
from app.agents.registry import AgentEvent, AgentExecutionError

REQUEST_LIMIT = 4
STREAM_DEBOUNCE_SECONDS = 0.15

Emit = Callable[[AgentEvent], Awaitable[None]]


async def _no_emit(_event: AgentEvent) -> None:
    return None


@dataclass(frozen=True, slots=True)
class GenerationResult:
    report: ProspectReport
    usage: dict[str, int]
    duration_ms: int


async def generate_report(
    brief: ProspectBrief,
    profile: CandidateProfile,
    index: EvidenceIndex,
    model: Model | str,
    model_settings: ModelSettings | None,
    timeout_seconds: float,
    emit: Emit = _no_emit,
) -> GenerationResult:
    started = time.monotonic()
    prompt = build_user_prompt(brief, profile)
    try:
        async with asyncio.timeout(timeout_seconds):
            async with prospect_agent.iter(
                prompt,
                model=model,
                model_settings=model_settings,
                deps=ProspectDeps(index=index),
                usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
            ) as run:
                async for node in run:
                    if Agent.is_model_request_node(node):
                        async with node.stream(run.ctx) as stream:
                            await _emit_progress(stream, emit)
    except TimeoutError as exc:
        raise AgentExecutionError("agent_timeout", "The generation timed out.") from exc
    except ContentFilterError as exc:
        raise AgentExecutionError("agent_refused", "The model refused the request.") from exc
    except ModelAPIError as exc:
        raise AgentExecutionError(
            "agent_provider_error", "The model provider returned an error."
        ) from exc
    except (UnexpectedModelBehavior, UsageLimitExceeded) as exc:
        raise AgentExecutionError(
            "agent_output_invalid", "The model did not produce a valid grounded report."
        ) from exc
    except AgentRunError as exc:  # any other run failure (e.g. concurrency limit)
        raise AgentExecutionError(
            "agent_provider_error", "The model provider returned an error."
        ) from exc
    if run.result is None:  # pragma: no cover - iteration always ends with a result
        raise AgentExecutionError("agent_output_invalid", "No report was produced.")
    report = run.result.output
    usage = run.result.usage
    return GenerationResult(
        report=report,
        usage={"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens},
        duration_ms=int((time.monotonic() - started) * 1000),
    )


async def _emit_progress(stream: AgentStream[ProspectDeps, ProspectReport], emit: Emit) -> None:
    """Forward partial snapshots as progress events.

    The final validation inside `stream_output` cannot retry; when it rejects the output
    (unknown ids), swallow it here: the agent graph validates the same response right after
    the stream, retries with feedback or fails with the real error.
    """
    try:
        async for partial in stream.stream_output(debounce_by=STREAM_DEBOUNCE_SECONDS):
            await emit(_progress(partial))
    except UnexpectedModelBehavior as exc:
        if not isinstance(exc.__cause__, ModelRetry | ValidationError):
            raise


def _progress(partial: ProspectReport) -> AgentEvent:
    """Progress from a (possibly incomplete) snapshot; only counts and the summary text."""
    return AgentEvent(
        "progress",
        {
            "summary": getattr(partial, "opportunity_summary", "") or "",
            "matches": len(getattr(partial, "matches", None) or []),
            "gaps": len(getattr(partial, "gaps", None) or []),
        },
    )
