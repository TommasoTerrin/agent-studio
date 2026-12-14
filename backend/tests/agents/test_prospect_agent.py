import asyncio
from collections.abc import AsyncIterator
from typing import Any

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

from app.agents.prospect.agent import INSTRUCTIONS
from app.agents.prospect.runner import GenerationResult, generate_report
from app.agents.prospect.schemas import ProspectBrief, ProspectReport
from app.agents.registry import AgentExecutionError
from app.profile import EvidenceIndex, load_profile

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
BRIEF = ProspectBrief(
    company_name="Acme",
    role_title="Backend Engineer",
    job_description="We need a backend engineer with Python and PostgreSQL experience.",
)


def report_json(evidence_id: str, experience_ids: tuple[str, ...] = ("exp-1",)) -> str:
    data: dict[str, Any] = {
        "opportunity_summary": "Backend role.",
        "candidate_headline": "Engineer",
        "matches": [
            {
                "requirement": "Python",
                "strength": "strong",
                "explanation": "Python everywhere.",
                "evidence_ids": [evidence_id],
            }
        ],
        "relevant_experience_ids": list(experience_ids),
        "value_proposition": ["Reliable"],
        "introduction": "Hello.",
        "recommendation": {"level": "good_fit", "rationale": "Aligned."},
    }
    return ProspectReport.model_validate(data).model_dump_json()


def scripted(*texts: str) -> tuple[FunctionModel, list[int]]:
    calls: list[int] = []

    def pick() -> str:
        text = texts[min(len(calls), len(texts) - 1)]
        calls.append(1)
        return text

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(pick())])

    async def stream(_messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        yield pick()

    return FunctionModel(respond, stream_function=stream), calls


async def run(model: FunctionModel) -> GenerationResult:
    return await generate_report(BRIEF, PROFILE, INDEX, model, None, 30)


async def test_valid_output_passes_first_time() -> None:
    model, calls = scripted(report_json("exp-1"))
    result = await run(model)
    assert len(calls) == 1
    assert result.report.matches[0].evidence_ids == ["exp-1"]
    assert result.duration_ms >= 0


async def test_unknown_id_triggers_retry_then_succeeds() -> None:
    model, calls = scripted(report_json("exp-999"), report_json("exp-1"))
    result = await run(model)
    assert len(calls) == 2
    assert "exp-999" not in result.report.model_dump_json()


async def test_persistent_unknown_ids_fail_with_output_invalid() -> None:
    model, _ = scripted(report_json("exp-999"))
    with pytest.raises(AgentExecutionError) as exc:
        await run(model)
    assert exc.value.code == "agent_output_invalid"


async def test_non_experience_id_in_relevant_experience_triggers_retry() -> None:
    model, calls = scripted(
        report_json("exp-1", ("proj-1", "exp-2.d1")), report_json("exp-1", ("exp-1",))
    )
    result = await run(model)
    assert len(calls) == 2
    assert result.report.relevant_experience_ids == ["exp-1"]


async def test_persistent_non_experience_ids_fail_with_output_invalid() -> None:
    model, _ = scripted(report_json("exp-1", ("proj-1",)))
    with pytest.raises(AgentExecutionError) as exc:
        await run(model)
    assert exc.value.code == "agent_output_invalid"


async def test_schema_invalid_output_eventually_fails_with_output_invalid() -> None:
    model, _ = scripted('{"nope": true}')
    with pytest.raises(AgentExecutionError) as exc:
        await run(model)
    assert exc.value.code == "agent_output_invalid"


def test_instructions_state_grounding_and_injection_rules() -> None:
    assert "untrusted" in INSTRUCTIONS
    assert "<opportunity>" in INSTRUCTIONS
    assert "GAP" in INSTRUCTIONS


def raising(exc: Exception) -> FunctionModel:
    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise exc

    async def stream(_messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        raise exc
        yield ""  # pragma: no cover

    return FunctionModel(respond, stream_function=stream)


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
    with pytest.raises(AgentExecutionError) as caught:
        await run(raising(exc))
    assert caught.value.code == code


async def test_timeout_maps_to_agent_timeout() -> None:
    async def slow(_messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        await asyncio.sleep(5)
        yield report_json("exp-1")

    with pytest.raises(AgentExecutionError) as caught:
        await generate_report(
            BRIEF, PROFILE, INDEX, FunctionModel(stream_function=slow), None, 0.05
        )
    assert caught.value.code == "agent_timeout"


async def test_progress_events_arrive_before_completion() -> None:
    from app.agents.model_factory import build_model
    from app.agents.registry import AgentEvent
    from app.core.settings import Settings

    settings = Settings(  # pyright: ignore[reportCallIssue]
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        agent_model="test",
        jwt_secret_key="x",  # pyright: ignore[reportArgumentType]
        postgres_password="x",  # pyright: ignore[reportArgumentType]
    )
    from app.agents.prospect.offline import make_test_report

    model, _ = build_model(settings, lambda prompt: make_test_report(PROFILE, prompt))
    events: list[AgentEvent] = []
    finished = False

    async def emit(event: AgentEvent) -> None:
        assert not finished
        events.append(event)

    result = await generate_report(BRIEF, PROFILE, INDEX, model, None, 30, emit)
    finished = True
    assert events
    assert all(e.type == "progress" for e in events)
    assert events[-1].data["summary"] == result.report.opportunity_summary
    assert events[-1].data["matches"] == len(result.report.matches)
