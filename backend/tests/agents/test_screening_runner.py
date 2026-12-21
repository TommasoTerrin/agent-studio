import asyncio
import itertools
import re
from typing import Any

import pytest
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.exceptions import (
    AgentRunError,
    ConcurrencyLimitExceeded,
    ContentFilterError,
    ModelAPIError,
    ModelFeatureUnsupportedError,
    ModelHTTPError,
    UserError,
)
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage

from app.agents.model_factory import BuiltModel, last_user_prompt
from app.agents.registry import AgentEvent, AgentExecutionError
from app.agents.screening.inputs import ScreeningInputBase, screening_input_model
from app.agents.screening.runner import analyse_postings
from app.agents.screening.schemas import PostingAnalysis
from app.profile import EvidenceIndex, load_profile

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
INPUT_MODEL = screening_input_model(6)


def postings(count: int) -> list[dict[str, str]]:
    return [{"label": f"P{n}", "text": f"MARKER-{n} " + "x" * 60} for n in range(1, count + 1)]


def screening_input(count: int = 3) -> ScreeningInputBase:
    return INPUT_MODEL.model_validate({"postings": postings(count)})


def analysis_json() -> str:
    return PostingAnalysis.model_validate(
        {
            "role_title": "Engineer",
            "company": "Acme",
            "summary": "Needs an engineer.",
            "requirements": [
                {
                    "requirement": "Python",
                    "priority": "must_have",
                    "status": "met",
                    "evidence_ids": ["exp-1"],
                    "explanation": "Used at Acme.",
                }
            ],
        }
    ).model_dump_json()


def marker(messages: list[ModelMessage]) -> int:
    match = re.search(r"MARKER-(\d+)", last_user_prompt(messages))
    return int(match.group(1)) if match else 0


def timed_model(delays: dict[int, float]) -> FunctionModel:
    async def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        await asyncio.sleep(delays.get(marker(messages), 0))
        return ModelResponse(parts=[TextPart(analysis_json())])

    return FunctionModel(respond)


def usage_model() -> FunctionModel:
    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        usage = RequestUsage(input_tokens=10, output_tokens=5)
        return ModelResponse(parts=[TextPart(analysis_json())], usage=usage)

    return FunctionModel(respond)


def built(model: FunctionModel) -> BuiltModel:
    return BuiltModel(model, None, "native")


def raising_on(number: int, exc: Exception) -> FunctionModel:
    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        if marker(messages) == number:
            raise exc
        return ModelResponse(parts=[TextPart(analysis_json())])

    return FunctionModel(respond)


async def test_results_in_input_order() -> None:
    model = timed_model({1: 0.06, 2: 0.03, 3: 0.0})
    run = await analyse_postings(screening_input(3), PROFILE, INDEX, built(model), 30)
    assert [posting.index for posting in run.postings] == [1, 2, 3]
    assert [posting.name for posting in run.postings] == ["P1", "P2", "P3"]
    assert run.duration_ms >= 0


async def test_usage_is_summed() -> None:
    run = await analyse_postings(screening_input(3), PROFILE, INDEX, built(usage_model()), 30)
    assert run.usage == {"input_tokens": 30, "output_tokens": 15, "requests": 3}


async def test_progress_lines_grow_per_posting() -> None:
    summaries: list[str] = []

    async def emit(event: AgentEvent) -> None:
        summaries.append(str(event.data["summary"]))

    model = timed_model({1: 0.03, 2: 0.02, 3: 0.01})
    await analyse_postings(screening_input(3), PROFILE, INDEX, built(model), 30, emit)
    assert len(summaries) == 3
    assert all(later.startswith(earlier) for earlier, later in itertools.pairwise(summaries))
    assert [summary.count("Analysed ") for summary in summaries] == [1, 2, 3]
    # A blank line after each line: markdown renders one paragraph per posting, not one run-on line.
    assert all(summary.endswith("/100\n\n") for summary in summaries)
    assert [summary.count("\n\n") for summary in summaries] == [1, 2, 3]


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
async def test_provider_failures_map_to_distinct_codes(exc: Exception, code: str) -> None:
    model = raising_on(2, exc)
    with pytest.raises(AgentExecutionError) as caught:
        await analyse_postings(screening_input(3), PROFILE, INDEX, built(model), 30)
    assert caught.value.code == code


async def test_feature_unsupported_maps_to_not_configured() -> None:
    exc = ModelFeatureUnsupportedError("qwen/qwen3", "native_output", "No native output.")
    model = raising_on(2, exc)
    with pytest.raises(AgentExecutionError) as caught:
        await analyse_postings(screening_input(3), PROFILE, INDEX, built(model), 30)
    assert caught.value.code == "agent_not_configured"


async def test_user_error_maps_to_not_configured() -> None:
    model = raising_on(2, UserError("unsupported setting"))
    with pytest.raises(AgentExecutionError) as caught:
        await analyse_postings(screening_input(3), PROFILE, INDEX, built(model), 30)
    assert caught.value.code == "agent_not_configured"


async def test_timeout_maps_to_agent_timeout() -> None:
    async def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        await asyncio.sleep(5)
        return ModelResponse(parts=[TextPart(analysis_json())])

    with pytest.raises(AgentExecutionError) as caught:
        await analyse_postings(
            screening_input(2), PROFILE, INDEX, built(FunctionModel(respond)), 0.05
        )
    assert caught.value.code == "agent_timeout"


async def test_at_most_three_calls_in_flight() -> None:
    state: dict[str, Any] = {"in_flight": 0, "max": 0}

    async def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        state["in_flight"] += 1
        state["max"] = max(state["max"], state["in_flight"])
        await asyncio.sleep(0.05)
        state["in_flight"] -= 1
        return ModelResponse(parts=[TextPart(analysis_json())])

    await analyse_postings(screening_input(5), PROFILE, INDEX, built(FunctionModel(respond)), 30)
    assert state["max"] == 3
