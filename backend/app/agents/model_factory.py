"""The only module that knows about model providers.

`anthropic:*` builds an `AnthropicModel`; `test` is a deterministic offline model built from the
caller's responder; anything else is passed to Pydantic AI unchanged and resolved there
(`infer_model`); a string it cannot resolve is `agent_not_configured`.
"""

from collections.abc import AsyncIterator, Callable

from pydantic import BaseModel
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import ModelMessage, ModelRequest, UserPromptPart
from pydantic_ai.models import Model, infer_model
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.settings import ModelSettings

from app.agents.registry import AgentExecutionError
from app.core.settings import Settings

TEST_MODEL_NAME = "test"

_MAX_CHUNK = 40

OfflineResponder = Callable[[str], BaseModel]


def build_model(
    settings: Settings, offline: OfflineResponder | None = None
) -> tuple[Model | str, ModelSettings | None]:
    name = settings.agent_model
    if name == TEST_MODEL_NAME:
        if offline is None:
            raise ValueError("AGENT_MODEL=test needs an offline responder from the calling agent")
        return _test_model(offline), None
    provider, _, model_id = name.partition(":")
    if provider == "anthropic":
        if not model_id:
            raise AgentExecutionError("agent_not_configured", "AGENT_MODEL names no model id.")
        if settings.anthropic_api_key is None or not settings.anthropic_api_key.get_secret_value():
            raise AgentExecutionError(
                "agent_not_configured", "ANTHROPIC_API_KEY is not set for a real model run."
            )
        model = AnthropicModel(
            model_id,
            provider=AnthropicProvider(api_key=settings.anthropic_api_key.get_secret_value()),
        )
        return model, AnthropicModelSettings(anthropic_effort=settings.agent_effort)
    # Resolve now, so an unknown or uninstalled provider fails with a stable code instead of a
    # raw exception in the middle of a run.
    try:
        return infer_model(name), None
    except (UserError, ImportError, ValueError) as exc:
        raise AgentExecutionError(
            "agent_not_configured", "AGENT_MODEL names a model that cannot be used here."
        ) from exc


def last_user_prompt(messages: list[ModelMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, ModelRequest):
            for part in reversed(message.parts):
                if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                    return part.content
    return ""


def _test_model(offline: OfflineResponder) -> FunctionModel:
    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        document = offline(last_user_prompt(messages))
        return ModelResponse(parts=[TextPart(document.model_dump_json())])

    async def stream(messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        text = offline(last_user_prompt(messages)).model_dump_json()
        for start in range(0, len(text), _MAX_CHUNK):
            yield text[start : start + _MAX_CHUNK]

    return FunctionModel(respond, stream_function=stream, model_name=TEST_MODEL_NAME)
