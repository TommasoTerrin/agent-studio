import asyncio

import pytest
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.exceptions import (
    AgentRunError,
    ConcurrencyLimitExceeded,
    ContentFilterError,
    ModelAPIError,
    ModelHTTPError,
)
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage

from app.agents.model_factory import BuiltModel
from app.agents.registry import AgentExecutionError
from app.agents.screening.tailoring.agent import TailorDeps
from app.agents.screening.tailoring.runner import propose
from app.agents.screening.tailoring.schemas import TailorOutput
from app.profile import EvidenceIndex, load_profile

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
HEADLINES = PROFILE.headline_options
DEPS = TailorDeps(index=INDEX, requirement_count=6, headline_options=HEADLINES)
PROMPT = "Write the summary proposal."


def sentence(
    text: str, refs: tuple[int, ...] = (), ids: tuple[str, ...] = ("exp-1",)
) -> dict[str, object]:
    return {"text": text, "requirement_refs": list(refs), "evidence_ids": list(ids)}


def words(count: int, word: str = "word") -> str:
    return " ".join([word] * count)


def output_json(sentences: list[dict[str, object]]) -> str:
    return TailorOutput.model_validate(
        {"headline": HEADLINES[0], "sentences": sentences}
    ).model_dump_json()


def valid_json() -> str:
    return output_json([sentence(words(35, "alpha"), (1,)), sentence(words(30, "beta"), (2,))])


def built(model: FunctionModel) -> BuiltModel:
    return BuiltModel(model, None, "native")


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (ModelHTTPError(503, "claude"), "agent_provider_error"),
        (ModelAPIError("claude", "boom"), "agent_provider_error"),
        (ContentFilterError("refused"), "agent_refused"),
        (ConcurrencyLimitExceeded("too many runs"), "agent_provider_error"),
        (AgentRunError("other run failure"), "agent_provider_error"),
    ],
)
async def test_provider_failures_map_to_codes(exc: Exception, code: str) -> None:
    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise exc

    with pytest.raises(AgentExecutionError) as caught:
        await propose(PROMPT, DEPS, built(FunctionModel(respond)), 30)
    assert caught.value.code == code


async def test_timeout_maps_to_agent_timeout() -> None:
    async def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        await asyncio.sleep(5)
        return ModelResponse(parts=[TextPart(valid_json())])

    with pytest.raises(AgentExecutionError) as caught:
        await propose(PROMPT, DEPS, built(FunctionModel(respond)), 0.05)
    assert caught.value.code == "agent_timeout"


async def test_invalid_output_maps_to_agent_output_invalid() -> None:
    too_long = output_json([sentence(words(46, "alpha"), (1,)), sentence(words(45, "beta"), (2,))])

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(too_long)])

    with pytest.raises(AgentExecutionError) as caught:
        await propose(PROMPT, DEPS, built(FunctionModel(respond)), 30)
    assert caught.value.code == "agent_output_invalid"


async def test_usage_recorded() -> None:
    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        usage = RequestUsage(input_tokens=10, output_tokens=5)
        return ModelResponse(parts=[TextPart(valid_json())], usage=usage)

    run = await propose(PROMPT, DEPS, built(FunctionModel(respond)), 30)

    assert run.usage == {"input_tokens": 10, "output_tokens": 5, "requests": 1}
    assert run.duration_ms >= 0
    assert run.output.headline == HEADLINES[0]
