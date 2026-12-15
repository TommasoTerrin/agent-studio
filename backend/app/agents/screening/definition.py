"""The Job Screening agent wired into the registry: postings -> grounded, ranked report."""

import math
from datetime import UTC, datetime

from pydantic import BaseModel

from app.agents.model_factory import build_model
from app.agents.registry import AgentEvent, AgentResult, AgentRunContext
from app.agents.screening.offline import make_test_analysis
from app.agents.screening.render import render_screening
from app.agents.screening.runner import analyse_postings
from app.agents.screening.schemas import (
    GroundedPosting,
    ScreeningInputBase,
    ScreeningResult,
    screening_input_model,
)
from app.agents.screening.scoring import rank
from app.core.settings import Settings
from app.profile import EvidenceIndex, Profile

AGENT_ID = "job-screening"
GROUP_SIZE = 3


class JobScreeningAgent:
    id = AGENT_ID
    name = "Job Screening"
    description = (
        "Screens one or more job postings against the candidate profile and ranks them in a "
        "grounded, printable report."
    )
    cost_unit_size = GROUP_SIZE

    def __init__(self, settings: Settings, profile: Profile, index: EvidenceIndex) -> None:
        self._profile = profile
        self._index = index
        self.credit_cost = settings.credits_screening_group_cost
        self.input_model = screening_input_model(settings.screening_max_postings)

    def credit_cost_for(self, input: BaseModel) -> int:
        postings = ScreeningInputBase.model_validate(input).postings
        return self.credit_cost * math.ceil(len(postings) / self.cost_unit_size)

    def conversation_title(self, input: BaseModel) -> str:
        postings = ScreeningInputBase.model_validate(input).postings
        label = postings[0].label.strip()
        if label:
            more = f" (+{len(postings) - 1} more)" if len(postings) > 1 else ""
            return f"Screening · {label}{more}"
        suffix = "" if len(postings) == 1 else "s"
        return f"Screening · {len(postings)} posting{suffix}"

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        screening_input = ScreeningInputBase.model_validate(input)
        settings = ctx.settings
        model, model_settings = build_model(
            settings, lambda prompt: make_test_analysis(self._profile, prompt)
        )
        progress: list[str] = []

        async def emit(event: AgentEvent) -> None:
            if event.type == "progress":
                progress.append(str(event.data.get("summary", "")))
            await ctx.emit(event)

        run = await analyse_postings(
            screening_input,
            self._profile,
            self._index,
            model,
            model_settings,
            settings.agent_timeout_seconds,
            emit,
        )
        ranked = rank(run.postings)
        # Progress lines already end with a blank line, so the ranking starts its own paragraph.
        summary = (progress[-1] if progress else "") + _ranked_lines(ranked)
        await ctx.emit(AgentEvent("progress", {"summary": summary}))
        await ctx.emit(AgentEvent("rendering"))
        generated_on = datetime.now(UTC).date()
        html = render_screening(
            ranked, self._profile, self._index, screening_input.context, generated_on
        )
        count = len(ranked)
        plural = "s" if count != 1 else ""
        return AgentResult(
            output=ScreeningResult(postings=ranked),
            artifact_bytes=html.encode("utf-8"),
            artifact_mime="text/html",
            artifact_title=f"Job screening · {count} posting{plural}",
            model_name=settings.agent_model,
            usage={**run.usage, "duration_ms": run.duration_ms},
            summary=summary,
            filename_hint=f"screening-{count}-postings-{generated_on.isoformat()}",
        )


def _ranked_lines(postings: list[GroundedPosting]) -> str:
    lines: list[str] = []
    for posting in postings:
        line = f"{posting.rank}. {posting.name} — {posting.score}/100"
        missing = len(posting.missing_must_haves)
        if missing:
            suffix = "must-have" if missing == 1 else "must-haves"
            line += f" ({missing} missing {suffix})"
        lines.append(line)
    return "\n".join(lines)
