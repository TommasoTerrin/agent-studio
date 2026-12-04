"""Runs the prospect agent with limits and maps failures to stable error codes."""

import asyncio
import time
from dataclasses import dataclass

from pydantic_ai import UnexpectedModelBehavior
from pydantic_ai.exceptions import ContentFilterError, ModelAPIError, UsageLimitExceeded
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from app.agents.prospect.agent import ProspectDeps, prospect_agent
from app.agents.prospect.profile import CandidateProfile, EvidenceIndex
from app.agents.prospect.prompt import build_user_prompt
from app.agents.prospect.schemas import ProspectBrief, ProspectReport
from app.agents.registry import AgentExecutionError

REQUEST_LIMIT = 4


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
) -> GenerationResult:
    started = time.monotonic()
    prompt = build_user_prompt(brief, profile)
    try:
        async with asyncio.timeout(timeout_seconds):
            result = await prospect_agent.run(
                prompt,
                model=model,
                model_settings=model_settings,
                deps=ProspectDeps(index=index),
                usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
            )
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
    usage = result.usage
    return GenerationResult(
        report=result.output,
        usage={"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens},
        duration_ms=int((time.monotonic() - started) * 1000),
    )
