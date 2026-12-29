"""The Workout agent: structured draft output from a free-text description."""

from pydantic_ai import Agent, NativeOutput, PromptedOutput
from pydantic_ai.output import OutputSpec

from app.agents.model_factory import OutputMode
from app.agents.workout.prompt import INSTRUCTIONS
from app.agents.workout.schemas import WorkoutModelOutput

OUTPUT_RETRIES = 2


def _build(output_type: OutputSpec[WorkoutModelOutput]) -> Agent[None, WorkoutModelOutput]:
    return Agent(
        None,
        output_type=output_type,
        instructions=INSTRUCTIONS,
        retries=OUTPUT_RETRIES,
        name="workout_draft",
    )


draft_agent: Agent[None, WorkoutModelOutput] = _build(NativeOutput(WorkoutModelOutput))
_prompted_agent: Agent[None, WorkoutModelOutput] = _build(PromptedOutput(WorkoutModelOutput))


def draft_agent_for(mode: OutputMode) -> Agent[None, WorkoutModelOutput]:
    """The agent that requests structured output the way the selected model supports it."""
    return draft_agent if mode == "native" else _prompted_agent
