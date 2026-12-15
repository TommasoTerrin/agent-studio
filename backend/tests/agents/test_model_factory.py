import pytest
from pydantic import BaseModel, SecretStr
from pydantic_ai import Agent, ModelResponse, NativeOutput, TextPart
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.function import FunctionModel

from app.agents import model_factory
from app.agents.model_factory import build_model
from app.agents.registry import AgentExecutionError
from app.core.settings import Settings

pytestmark = pytest.mark.unit


class Answer(BaseModel):
    text: str


def test_anthropic_model_with_effort(settings: Settings) -> None:
    s = settings.model_copy(
        update={
            "agent_model": "anthropic:claude-opus-5-5",
            "anthropic_api_key": SecretStr("sk-not-real"),
            "agent_effort": "medium",
        }
    )
    model, model_settings = build_model(s)
    assert isinstance(model, AnthropicModel)
    assert model_settings is not None
    assert model_settings.get("anthropic_effort") == "medium"  # pyright: ignore[reportAttributeAccessIssue]


def test_anthropic_requires_api_key(settings: Settings) -> None:
    s = settings.model_copy(update={"agent_model": "anthropic:claude-opus-5-5"})
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"


def test_other_providers_pass_through_to_pydantic_ai(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    resolved = FunctionModel(lambda _m, _i: ModelResponse(parts=[TextPart("x")]))
    seen: list[str] = []

    def fake_infer(name: str) -> FunctionModel:
        seen.append(name)
        return resolved

    monkeypatch.setattr(model_factory, "infer_model", fake_infer)
    s = settings.model_copy(update={"agent_model": "other:some-model"})
    assert build_model(s) == (resolved, None)
    assert seen == ["other:some-model"]


@pytest.mark.parametrize("name", ["openai:gpt-whatever", "anthropic:", "nonsense"])
def test_unresolvable_model_is_not_configured(settings: Settings, name: str) -> None:
    s = settings.model_copy(update={"agent_model": name})
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"


def test_test_model_needs_a_responder(settings: Settings) -> None:
    with pytest.raises(ValueError, match="offline responder"):
        build_model(settings)


async def test_test_model_uses_the_given_responder(settings: Settings) -> None:
    prompts: list[str] = []

    def responder(prompt: str) -> Answer:
        prompts.append(prompt)
        return Answer(text="ok")

    model, model_settings = build_model(settings, responder)
    assert isinstance(model, FunctionModel)
    assert model_settings is None
    agent = Agent(model, output_type=NativeOutput(Answer))
    result = await agent.run("Analyse this")
    assert result.output.text == "ok"
    assert prompts == ["Analyse this"]


def test_blank_api_key_counts_as_missing(settings: Settings) -> None:
    s = settings.model_copy(
        update={"agent_model": "anthropic:claude-opus-5-5", "anthropic_api_key": SecretStr("")}
    )
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"
