"""The CV Tailoring agent: structured summary proposal plus the grounding validator."""

from dataclasses import dataclass
from pathlib import Path

from pydantic_ai import Agent, ModelRetry, NativeOutput, RunContext

from app.agents.screening.tailoring.grounding import check_proposal
from app.agents.screening.tailoring.schemas import TailorOutput
from app.profile import EvidenceIndex

INSTRUCTIONS = (Path(__file__).parent / "instructions.md").read_text(encoding="utf-8")
OUTPUT_RETRIES = 2


@dataclass(frozen=True, slots=True)
class TailorDeps:
    index: EvidenceIndex
    requirement_count: int
    headline_options: list[str]


tailor_agent: Agent[TailorDeps, TailorOutput] = Agent(
    None,
    deps_type=TailorDeps,
    output_type=NativeOutput(TailorOutput),
    instructions=INSTRUCTIONS,
    retries=OUTPUT_RETRIES,
    name="cv_tailoring",
)


@tailor_agent.output_validator
def check_output(ctx: RunContext[TailorDeps], output: TailorOutput) -> TailorOutput:
    """All problems retry while attempts remain; on the last attempt only hard ones still raise."""
    if ctx.partial_output:  # streaming snapshot, not the final answer
        return output
    problems = check_proposal(
        output, ctx.deps.index, ctx.deps.requirement_count, ctx.deps.headline_options
    )
    if problems.hard or (problems.soft and ctx.retry < ctx.max_retries):
        raise ModelRetry(problems.message())
    return output
