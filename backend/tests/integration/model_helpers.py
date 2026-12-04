"""Fake models for run lifecycle tests: nothing here ever reaches a real provider."""

import asyncio
from collections.abc import AsyncIterator, Callable

import pytest
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents.model_factory import _last_user_prompt, make_test_report  # pyright: ignore[reportPrivateUsage]
from app.agents.prospect import definition
from app.agents.prospect.profile import load_profile


def failing_model(
    make_error: Callable[[], Exception] | None = None,
    *,
    text: str | None = None,
    sleep: float = 0,
) -> FunctionModel:
    """A FunctionModel that raises `make_error()`, returns `text`, or sleeps first."""

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        if make_error is not None:
            raise make_error()
        return ModelResponse(parts=[TextPart(text or "")])

    async def stream(_messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        if sleep:
            await asyncio.sleep(sleep)
        if make_error is not None:
            raise make_error()
        yield text or ""

    return FunctionModel(respond, stream_function=stream)


def use_model(monkeypatch: pytest.MonkeyPatch, model: FunctionModel) -> None:
    """Make the Prospect Generator use `model` instead of the configured one."""

    def build(_settings: object, _profile: object = None) -> tuple[FunctionModel, None]:
        return model, None

    monkeypatch.setattr(definition, "build_model", build)


def gated_success_model(gate: asyncio.Event) -> FunctionModel:
    """Like the `test` model (grounded report from the synthetic profile) but waits for `gate`."""
    profile = load_profile("profiles/example.synthetic.yaml")

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        report = make_test_report(profile, _last_user_prompt(messages))
        return ModelResponse(parts=[TextPart(report.model_dump_json())])

    async def stream(messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        await gate.wait()
        yield make_test_report(profile, _last_user_prompt(messages)).model_dump_json()

    return FunctionModel(respond, stream_function=stream)
