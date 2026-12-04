"""The Prospect Generator agent: structured output plus a grounding validator."""

from dataclasses import dataclass
from pathlib import Path

from pydantic_ai import Agent, ModelRetry, NativeOutput, RunContext

from app.agents.prospect.profile import EvidenceIndex
from app.agents.prospect.schemas import ProspectReport

INSTRUCTIONS = (Path(__file__).parent / "instructions.md").read_text(encoding="utf-8")
OUTPUT_RETRIES = 2


@dataclass(frozen=True, slots=True)
class ProspectDeps:
    index: EvidenceIndex


def unknown_ids(report: ProspectReport, index: EvidenceIndex) -> list[str]:
    """Evidence/experience ids used by the report that the profile does not define."""
    used = [i for m in report.matches for i in m.evidence_ids] + report.relevant_experience_ids
    return sorted({i for i in used if i not in index})


prospect_agent: Agent[ProspectDeps, ProspectReport] = Agent(
    None,
    deps_type=ProspectDeps,
    output_type=NativeOutput(ProspectReport),
    instructions=INSTRUCTIONS,
    retries=OUTPUT_RETRIES,
    name="prospect_generator",
)


@prospect_agent.output_validator
def check_grounding(ctx: RunContext[ProspectDeps], report: ProspectReport) -> ProspectReport:
    if ctx.partial_output:  # streaming snapshot, not the final answer
        return report
    unknown = unknown_ids(report, ctx.deps.index)
    if unknown:
        raise ModelRetry(
            "These ids do not exist in the candidate profile: "
            + ", ".join(unknown)
            + ". Use only ids in <candidate_profile>; move unsupported requirements to gaps."
        )
    return report
