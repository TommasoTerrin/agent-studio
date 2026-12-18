"""The only module that knows about model providers.

`test` is a deterministic offline model built from the caller's responder; anything else is
passed to Pydantic AI unchanged and resolved there (`infer_model`); a string it cannot resolve is
`agent_not_configured`.
"""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import ModelMessage, ModelRequest, UserPromptPart
from pydantic_ai.models import Model, infer_model
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider
from pydantic_ai.settings import ModelSettings

from app.agents.registry import AgentExecutionError
from app.core.settings import Settings

TEST_MODEL_NAME = "test"
COMPATIBLE_PROVIDER = "openai-compatible"

_MAX_CHUNK = 40

OfflineResponder = Callable[[str], BaseModel]

OutputMode = Literal["native", "prompted"]


@dataclass(frozen=True, slots=True)
class BuiltModel:
    """The model for one run, its settings, and how structured output has to be requested."""

    model: Model
    settings: ModelSettings | None
    output_mode: OutputMode


def build_model(settings: Settings, offline: OfflineResponder | None = None) -> BuiltModel:
    name = settings.agent_model
    if name == TEST_MODEL_NAME:
        if offline is None:
            raise ValueError("AGENT_MODEL=test needs an offline responder from the calling agent")
        return BuiltModel(_test_model(offline), None, "native")
    provider, _, model_id = name.partition(":")
    if provider == COMPATIBLE_PROVIDER:
        return _compatible_model(settings, model_id)
    # Resolve now, so an unknown or uninstalled provider fails with a stable code instead of a
    # raw exception in the middle of a run.
    try:
        model = infer_model(name)
    except (UserError, ImportError, ValueError) as exc:
        raise AgentExecutionError(
            "agent_not_configured", "AGENT_MODEL names a model that cannot be used here."
        ) from exc
    return BuiltModel(model, None, _output_mode(model))


def _compatible_model(settings: Settings, model_id: str) -> BuiltModel:
    """Chat Completions against the configured OpenAI-compatible endpoint, key from settings."""
    if not model_id.strip():
        raise AgentExecutionError("agent_not_configured", "AGENT_MODEL names no model id.")
    base_url = (settings.openai_compatible_base_url or "").strip()
    if not base_url:
        raise AgentExecutionError(
            "agent_not_configured",
            "OPENAI_COMPATIBLE_BASE_URL is not set for openai-compatible models.",
        )
    secret = settings.openai_compatible_api_key
    api_key = secret.get_secret_value().strip() if secret is not None else ""
    provider = OpenAICompatibleProvider(
        COMPATIBLE_PROVIDER, base_url=base_url, api_key=api_key or None
    )
    model = OpenAIChatModel(model_id, provider=provider)
    return BuiltModel(model, ModelSettings(thinking=settings.agent_effort), _output_mode(model))


def _output_mode(model: Model) -> OutputMode:
    """Native structured output when the model's profile supports JSON-schema output."""
    return "native" if model.profile.get("supports_json_schema_output", False) else "prompted"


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
