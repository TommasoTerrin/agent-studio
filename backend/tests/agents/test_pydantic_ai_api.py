"""Smoke test: the Pydantic AI APIs the screening agent relies on exist in the installed version."""

from pydantic import BaseModel
from pydantic_ai import Agent, ModelResponse, NativeOutput, TextPart, models
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider
from pydantic_ai.usage import UsageLimits


class Out(BaseModel):
    text: str


def _respond(_messages: list[object], _info: AgentInfo) -> ModelResponse:
    return ModelResponse(parts=[TextPart('{"text": "x"}')])


async def test_installed_api_surface() -> None:
    agent = Agent(FunctionModel(_respond), output_type=NativeOutput(Out))  # pyright: ignore[reportArgumentType]

    @agent.output_validator
    def check(out: Out) -> Out:
        return out

    result = await agent.run("hi", usage_limits=UsageLimits(request_limit=4))
    assert result.output.text == "x"
    assert result.usage.requests == 1  # `usage` is a property in v2
    assert hasattr(agent, "run_stream")
    assert isinstance(models.ALLOW_MODEL_REQUESTS, bool)
    assert OpenAIChatModel
    assert OpenAICompatibleProvider
