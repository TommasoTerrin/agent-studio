"""The Job Screening agent: structured output plus a retrying grounding validator."""

from dataclasses import dataclass
from pathlib import Path

from pydantic_ai import Agent, ModelRetry, NativeOutput, PromptedOutput, RunContext
from pydantic_ai.output import OutputSpec

from app.agents.model_factory import OutputMode
from app.agents.screening.schemas import PostingAnalysis
from app.profile import EvidenceIndex

INSTRUCTIONS = (Path(__file__).parent / "instructions.md").read_text(encoding="utf-8")
OUTPUT_RETRIES = 2


@dataclass(frozen=True, slots=True)
class ScreeningDeps:
    index: EvidenceIndex


def unknown_ids(analysis: PostingAnalysis, index: EvidenceIndex) -> list[str]:
    """Evidence ids cited by the analysis that the profile does not define."""
    used = [
        evidence_id
        for requirement in analysis.requirements
        for evidence_id in requirement.evidence_ids
    ]
    return sorted({evidence_id for evidence_id in used if evidence_id not in index})


def unevidenced_requirements(analysis: PostingAnalysis, index: EvidenceIndex) -> list[str]:
    """Requirements claimed met or partial with no known evidence id."""
    return [
        requirement.requirement
        for requirement in analysis.requirements
        if requirement.status in ("met", "partial")
        and not any(evidence_id in index for evidence_id in requirement.evidence_ids)
    ]


def _build(output_type: OutputSpec[PostingAnalysis]) -> Agent[ScreeningDeps, PostingAnalysis]:
    agent: Agent[ScreeningDeps, PostingAnalysis] = Agent(
        None,
        deps_type=ScreeningDeps,
        output_type=output_type,
        instructions=INSTRUCTIONS,
        retries=OUTPUT_RETRIES,
        name="job_screening",
    )

    @agent.output_validator
    def check_grounding(
        ctx: RunContext[ScreeningDeps], analysis: PostingAnalysis
    ) -> PostingAnalysis:
        if ctx.partial_output:  # streaming snapshot, not the final answer
            return analysis
        problems: list[str] = []
        unknown = unknown_ids(analysis, ctx.deps.index)
        if unknown:
            problems.append(
                "These ids do not exist in the candidate profile: "
                + ", ".join(unknown)
                + ". Cite only ids from <candidate_profile>."
            )
        unevidenced = unevidenced_requirements(analysis, ctx.deps.index)
        if unevidenced:
            problems.append(
                "These requirements claim met or partial with no valid evidence: "
                + "; ".join(unevidenced)
                + ". Cite only ids from <candidate_profile>, or mark the requirement missing."
            )
        if problems and ctx.retry < ctx.max_retries:
            raise ModelRetry(" ".join(problems))
        return analysis

    return agent


screening_agent: Agent[ScreeningDeps, PostingAnalysis] = _build(NativeOutput(PostingAnalysis))
_prompted_agent: Agent[ScreeningDeps, PostingAnalysis] = _build(PromptedOutput(PostingAnalysis))


def screening_agent_for(mode: OutputMode) -> Agent[ScreeningDeps, PostingAnalysis]:
    """The agent that requests structured output the way the selected model supports it."""
    return screening_agent if mode == "native" else _prompted_agent
