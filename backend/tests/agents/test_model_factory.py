import pytest
from pydantic import BaseModel
from pydantic_ai import Agent, ModelResponse, NativeOutput, TextPart
from pydantic_ai.models.function import FunctionModel

from app.agents import model_factory
from app.agents.model_factory import build_model
from app.agents.registry import AgentExecutionError
from app.core.settings import Settings

pytestmark = pytest.mark.unit


class Answer(BaseModel):
    text: str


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
    built = build_model(s)
    assert built.model == resolved
    assert built.settings is None
    assert seen == ["other:some-model"]


def test_test_model_is_native(settings: Settings) -> None:
    built = build_model(settings, lambda _prompt: Answer(text="ok"))
    assert built.output_mode == "native"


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

    built = build_model(settings, responder)
    assert isinstance(built.model, FunctionModel)
    assert built.settings is None
    agent = Agent(built.model, output_type=NativeOutput(Answer))
    result = await agent.run("Analyse this")
    assert result.output.text == "ok"
    assert prompts == ["Analyse this"]
