import pytest
from pydantic import BaseModel, SecretStr
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel

from app.agents.model_factory import build_model
from app.agents.registry import AgentExecutionError
from app.core.settings import Settings

pytestmark = pytest.mark.unit

BASE_URL = "https://llm.example.com/v1"
FAKE_KEY = "sk-not-real"


class Answer(BaseModel):
    text: str


def compatible_settings(settings: Settings, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "agent_model": "openai-compatible:openai/gpt-4o-mini",
        "openai_compatible_base_url": BASE_URL,
        "openai_compatible_api_key": SecretStr(FAKE_KEY),
    }
    values.update(overrides)
    return settings.model_copy(update=values)


def test_compatible_uses_base_url_and_key(settings: Settings) -> None:
    built = build_model(compatible_settings(settings))
    assert isinstance(built.model, OpenAIChatModel)
    assert built.model.base_url.rstrip("/") == BASE_URL
    assert built.model.client.api_key == FAKE_KEY


def test_compatible_without_key_is_allowed(settings: Settings) -> None:
    built = build_model(compatible_settings(settings, openai_compatible_api_key=None))
    assert isinstance(built.model, OpenAIChatModel)
    assert built.model.base_url.rstrip("/") == BASE_URL


def test_compatible_requires_base_url(settings: Settings) -> None:
    s = compatible_settings(settings, openai_compatible_base_url=None)
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"
    assert "OPENAI_COMPATIBLE_BASE_URL" in str(exc.value)


@pytest.mark.parametrize("model_id", ["anthropic/claude-sonnet-4.6", "llama3.3:70b"])
def test_model_id_keeps_slashes_and_colons(settings: Settings, model_id: str) -> None:
    s = compatible_settings(settings, agent_model=f"openai-compatible:{model_id}")
    built = build_model(s)
    assert isinstance(built.model, OpenAIChatModel)
    assert built.model.model_name == model_id


def test_compatible_effort_is_thinking_setting(settings: Settings) -> None:
    built = build_model(compatible_settings(settings, agent_effort="medium"))
    assert built.settings is not None
    assert built.settings.get("thinking") == "medium"


def test_environment_keys_are_ignored(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://env.example.com/v1")
    unconfigured = compatible_settings(settings, openai_compatible_base_url=None)
    with pytest.raises(AgentExecutionError) as exc:
        build_model(unconfigured)
    assert exc.value.code == "agent_not_configured"
    built = build_model(compatible_settings(settings, openai_compatible_api_key=None))
    assert isinstance(built.model, OpenAIChatModel)
    assert built.model.client.api_key != "sk-env"
    assert built.model.base_url.rstrip("/") == BASE_URL


@pytest.mark.parametrize(
    ("model_id", "mode"),
    [("deepseek/deepseek-chat", "prompted"), ("openai/gpt-4o-mini", "native")],
)
def test_compatible_output_mode_follows_profile(
    settings: Settings, model_id: str, mode: str
) -> None:
    s = compatible_settings(settings, agent_model=f"openai-compatible:{model_id}")
    assert build_model(s).output_mode == mode


@pytest.mark.parametrize(
    "name",
    ["anthropic:some-model", "anthropic:", "openai:gpt-4o-mini", "google:gemini-2.5", "nonsense"],
)
def test_unknown_provider_is_not_configured(settings: Settings, name: str) -> None:
    s = compatible_settings(settings, agent_model=name)
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"
    message = str(exc.value)
    assert "openai-compatible" in message
    assert "test" in message


def test_empty_model_id_is_not_configured(settings: Settings) -> None:
    s = compatible_settings(settings, agent_model="openai-compatible:")
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"
    assert "no model id" in str(exc.value).lower()


@pytest.mark.parametrize("base_url", ["", "   "])
def test_blank_base_url_counts_as_missing(settings: Settings, base_url: str) -> None:
    s = compatible_settings(settings, openai_compatible_base_url=base_url)
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"
    assert "OPENAI_COMPATIBLE_BASE_URL" in str(exc.value)


@pytest.mark.parametrize("key", ["", "   "])
def test_blank_api_key_counts_as_missing(settings: Settings, key: str) -> None:
    s = compatible_settings(settings, openai_compatible_api_key=SecretStr(key))
    built = build_model(s)
    assert isinstance(built.model, OpenAIChatModel)
    # The provider sends its own placeholder instead of an empty Bearer token.
    assert built.model.client.api_key == "api-key-not-set"


def test_messages_never_contain_secrets(settings: Settings) -> None:
    secret = "sk-secret-123"
    base_url = "https://llm.example.com/v1"
    cases: list[dict[str, object]] = [
        {"agent_model": "openai-compatible:openai/gpt-4o-mini", "openai_compatible_base_url": None},
        {"agent_model": "openai-compatible:openai/gpt-4o-mini", "openai_compatible_base_url": " "},
        {"agent_model": "openai-compatible:"},
        {"agent_model": "nonsense"},
    ]
    for overrides in cases:
        s = compatible_settings(settings, openai_compatible_api_key=SecretStr(secret), **overrides)
        with pytest.raises(AgentExecutionError) as exc:
            build_model(s)
        message = str(exc.value)
        assert secret not in message
        assert base_url not in message


def test_test_model_is_native(settings: Settings) -> None:
    built = build_model(settings, lambda _prompt: Answer(text="ok"))
    assert built.output_mode == "native"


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
