"""The Prospect Generator wired into the agent registry: brief -> agent -> HTML document."""

from datetime import UTC, datetime

from pydantic import BaseModel

from app.agents.model_factory import build_model
from app.agents.prospect.offline import make_test_report
from app.agents.prospect.render import render_report
from app.agents.prospect.runner import generate_report
from app.agents.prospect.schemas import ProspectBrief
from app.agents.registry import AgentEvent, AgentResult, AgentRunContext
from app.core.settings import Settings
from app.profile import EvidenceIndex, Profile

AGENT_ID = "prospect-generator"


class ProspectGeneratorAgent:
    id = AGENT_ID
    name = "Prospect Generator"
    description = (
        "Compares an opportunity with the candidate profile and writes a grounded, "
        "printable prospect document."
    )
    input_model: type[BaseModel] = ProspectBrief
    cost_unit_size = 1

    def __init__(self, settings: Settings, profile: Profile, index: EvidenceIndex) -> None:
        self._profile = profile
        self._index = index
        self.credit_cost = settings.credits_prospect_run_cost

    def credit_cost_for(self, input: BaseModel) -> int:
        return self.credit_cost

    def conversation_title(self, input: BaseModel) -> str:
        brief = ProspectBrief.model_validate(input)
        return f"{brief.role_title.strip()} · {brief.company_name.strip()}"

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        brief = ProspectBrief.model_validate(input)
        settings = ctx.settings
        model, model_settings = build_model(
            settings, lambda prompt: make_test_report(self._profile, prompt)
        )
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
            filename_hint=f"prospect {brief.role_title} {brief.company_name}",
        )
