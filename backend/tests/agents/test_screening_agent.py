from collections.abc import AsyncIterator
from typing import Any

import pytest
from pydantic_ai import ModelResponse, NativeOutput, PromptedOutput, TextPart
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents.screening.agent import (
    OUTPUT_RETRIES,
    ScreeningDeps,
    screening_agent,
    screening_agent_for,
)
from app.agents.screening.inputs import Posting
from app.agents.screening.prompt import build_posting_prompt
from app.agents.screening.schemas import PostingAnalysis
from app.agents.screening.scoring import ground_posting
from app.profile import EvidenceIndex, load_profile

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
PROMPT = build_posting_prompt(PROFILE, "", "We need a backend engineer with Python.")


def analysis_json(evidence_ids: tuple[str, ...] = ("exp-1",), status: str = "met") -> str:
    data: dict[str, Any] = {
        "role_title": "Backend Engineer",
        "company": "Acme",
        "summary": "Needs a backend engineer.",
        "requirements": [
            {
                "requirement": "Python",
                "priority": "must_have",
                "status": status,
                "evidence_ids": list(evidence_ids),
                "explanation": "Used at Acme.",
            }
        ],
    }
    return PostingAnalysis.model_validate(data).model_dump_json()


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


async def run(model: FunctionModel) -> PostingAnalysis:
    result = await screening_agent.run(PROMPT, model=model, deps=ScreeningDeps(INDEX))
    return result.output


async def test_valid_output_passes_first_time() -> None:
    model, calls = scripted(analysis_json())
    analysis = await run(model)
    assert len(calls) == 1
    assert analysis.requirements[0].evidence_ids == ["exp-1"]


async def test_unknown_id_corrected_on_retry() -> None:
    model, calls = scripted(analysis_json(("exp-999",)), analysis_json(("exp-1",)))
    analysis = await run(model)
    assert len(calls) == 2
    assert analysis.requirements[0].evidence_ids == ["exp-1"]


async def test_persistent_unknown_id_is_accepted_on_last_attempt() -> None:
    model, calls = scripted(analysis_json(("exp-999",)))
    analysis = await run(model)
    assert len(calls) == OUTPUT_RETRIES + 1
    assert analysis.requirements[0].evidence_ids == ["exp-999"]

    grounded = ground_posting(1, Posting(text="x" * 60), analysis, INDEX, PROFILE)
    requirement = grounded.requirements[0]
    assert requirement.status == "missing"
    assert requirement.unverified is True
    assert requirement.dropped_ids == ["exp-999"]


async def test_unevidenced_met_triggers_retry() -> None:
    model, calls = scripted(analysis_json(()), analysis_json(("exp-1",)))
    analysis = await run(model)
    assert len(calls) == 2
    assert analysis.requirements[0].evidence_ids == ["exp-1"]


async def test_schema_invalid_output_fails() -> None:
    model, _calls = scripted('{"summary": "no requirements"}')
    with pytest.raises(UnexpectedModelBehavior):
        await run(model)


async def test_prompted_agent_applies_same_grounding_retries() -> None:
    texts = [analysis_json(("exp-999",)), analysis_json(("exp-1",))]
    calls: list[ModelMessage] = []
    instructions: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        calls.append(messages[0])
        instructions.append(info.instructions or "")
        return ModelResponse(parts=[TextPart(texts[min(len(calls) - 1, len(texts) - 1)])])

    result = await screening_agent_for("prompted").run(
        PROMPT, model=FunctionModel(respond), deps=ScreeningDeps(INDEX)
    )
    assert len(calls) == 2
    assert result.output.requirements[0].evidence_ids == ["exp-1"]
    assert '"requirements"' in instructions[0]


def test_agent_for_mode_returns_matching_output_type() -> None:
    assert screening_agent_for("native") is screening_agent
    assert isinstance(screening_agent_for("native").output_type, NativeOutput)
    assert isinstance(screening_agent_for("prompted").output_type, PromptedOutput)
