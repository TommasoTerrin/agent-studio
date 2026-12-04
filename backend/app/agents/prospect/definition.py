"""The Prospect Generator wired into the agent registry: brief -> agent -> HTML document."""

from datetime import UTC, datetime

from pydantic import BaseModel

from app.agents.model_factory import build_model
from app.agents.prospect.profile import CandidateProfile, EvidenceIndex
from app.agents.prospect.render import render_report
from app.agents.prospect.runner import generate_report
from app.agents.prospect.schemas import ProspectBrief
from app.agents.registry import AgentEvent, AgentResult, AgentRunContext
from app.core.settings import Settings

AGENT_ID = "prospect-generator"


class ProspectGeneratorAgent:
    id = AGENT_ID
    name = "Prospect Generator"
    description = (
        "Compares an opportunity with the candidate profile and writes a grounded, "
        "printable prospect document."
    )
    input_model: type[BaseModel] = ProspectBrief

    def __init__(self, settings: Settings, profile: CandidateProfile, index: EvidenceIndex) -> None:
        self._profile = profile
        self._index = index
        self.credit_cost = settings.credits_prospect_run_cost

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        brief = ProspectBrief.model_validate(input)
        settings = ctx.settings
        model, model_settings = build_model(settings, self._profile)
        generation = await generate_report(
            brief,
            self._profile,
            self._index,
            model,
            model_settings,
            settings.agent_timeout_seconds,
            ctx.emit,
        )
        await ctx.emit(AgentEvent("rendering"))
        html = render_report(
            generation.report, brief, self._profile, self._index, datetime.now(UTC).date()
        )
        return AgentResult(
            output=generation.report,
            artifact_bytes=html.encode("utf-8"),
            artifact_mime="text/html",
            artifact_title=f"Prospect - {brief.role_title} at {brief.company_name}",
            model_name=settings.agent_model,
            usage={**generation.usage, "duration_ms": generation.duration_ms},
            summary=generation.report.opportunity_summary,
        )
