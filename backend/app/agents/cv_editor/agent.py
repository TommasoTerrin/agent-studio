"""The CV Editor rewrite agent: structured output plus the grounding validator."""

from dataclasses import dataclass
from pathlib import Path

from pydantic_ai import Agent, ModelRetry, NativeOutput, PromptedOutput, RunContext
from pydantic_ai.output import OutputSpec

from app.agents.cv_editor.grounding import Limits, check_rewrite
from app.agents.cv_editor.schemas import RewriteOutput
from app.agents.model_factory import OutputMode

INSTRUCTIONS = (Path(__file__).parent / "instructions.md").read_text(encoding="utf-8")
OUTPUT_RETRIES = 2


@dataclass(frozen=True, slots=True)
class RewriteDeps:
    """What the validator needs: the ids of this target, its limit and its own facts."""

    allowed_ids: tuple[str, ...]
    limits: Limits
    source_text: str


def _build(output_type: OutputSpec[RewriteOutput]) -> Agent[RewriteDeps, RewriteOutput]:
    agent: Agent[RewriteDeps, RewriteOutput] = Agent(
        None,
        deps_type=RewriteDeps,
        output_type=output_type,
        instructions=INSTRUCTIONS,
        retries=OUTPUT_RETRIES,
        name="cv_editor",
    )

    @agent.output_validator
    def check_output(ctx: RunContext[RewriteDeps], output: RewriteOutput) -> RewriteOutput:
        """All problems retry while attempts remain; on the last attempt only hard ones raise."""
        if ctx.partial_output:  # streaming snapshot, not the final answer
            return output
        problems = check_rewrite(
            output, ctx.deps.allowed_ids, ctx.deps.limits, ctx.deps.source_text
        )
        if problems.hard or (problems.soft and ctx.retry < ctx.max_retries):
            raise ModelRetry(problems.message())
        return output

    return agent


rewrite_agent: Agent[RewriteDeps, RewriteOutput] = _build(NativeOutput(RewriteOutput))
_prompted_agent: Agent[RewriteDeps, RewriteOutput] = _build(PromptedOutput(RewriteOutput))


def rewrite_agent_for(mode: OutputMode) -> Agent[RewriteDeps, RewriteOutput]:
    """The agent that requests structured output the way the selected model supports it."""
    return rewrite_agent if mode == "native" else _prompted_agent
