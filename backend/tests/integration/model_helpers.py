"""Fake models for run lifecycle tests: nothing here ever reaches a real provider."""

import asyncio
from collections.abc import AsyncIterator, Callable

import pytest
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents.cv_editor import definition as cv_editor_definition
from app.agents.model_factory import BuiltModel, last_user_prompt
from app.agents.screening import definition
from app.agents.screening.offline import make_test_analysis
from app.profile import load_profile


def failing_model(
    make_error: Callable[[], Exception] | None = None,
    *,
    text: str | None = None,
    sleep: float = 0,
) -> FunctionModel:
    """A FunctionModel that raises `make_error()`, returns `text`, or sleeps first.

    `respond` is async so the sleep also applies to non-streaming runs (`agent.run`).
    """

    async def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        if sleep:
            await asyncio.sleep(sleep)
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
    """Make the Job Screening agent use `model` instead of the configured one."""

    def build(_settings: object, _offline: object = None) -> BuiltModel:
        return BuiltModel(model, None, "native")

    monkeypatch.setattr(definition, "build_model", build)


def use_cv_editor_model(monkeypatch: pytest.MonkeyPatch, model: FunctionModel) -> None:
    """Make the CV Editor agent use `model` instead of the configured one."""

    def build(_settings: object, _offline: object = None) -> BuiltModel:
        return BuiltModel(model, None, "native")

    monkeypatch.setattr(cv_editor_definition, "build_model", build)


def gated_success_model(gate: asyncio.Event) -> FunctionModel:
    """Like the `test` model (grounded analysis from the synthetic profile) but waits for `gate`."""
    profile = load_profile("profiles/example.synthetic.yaml")

    async def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        await gate.wait()
        analysis = make_test_analysis(profile, last_user_prompt(messages))
        return ModelResponse(parts=[TextPart(analysis.model_dump_json())])

    async def stream(messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        await gate.wait()
        yield make_test_analysis(profile, last_user_prompt(messages)).model_dump_json()

    return FunctionModel(respond, stream_function=stream)
