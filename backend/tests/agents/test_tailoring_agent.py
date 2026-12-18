from collections.abc import AsyncIterator

import pytest
from pydantic_ai import ModelResponse, NativeOutput, PromptedOutput, TextPart
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents.screening.tailoring.agent import (
    OUTPUT_RETRIES,
    TailorDeps,
    tailor_agent,
    tailor_agent_for,
)
from app.agents.screening.tailoring.schemas import TailorOutput, summary_text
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


def output_json(sentences: list[dict[str, object]], headline: str | None = None) -> str:
    return TailorOutput.model_validate(
        {
            "headline": HEADLINES[0] if headline is None else headline,
            "sentences": sentences,
        }
    ).model_dump_json()


def valid_json() -> str:
    return output_json([sentence(words(35, "alpha"), (1,)), sentence(words(30, "beta"), (2,))])


def scripted(*texts: str) -> tuple[FunctionModel, list[list[ModelMessage]]]:
    calls: list[list[ModelMessage]] = []

    def pick() -> str:
        return texts[min(len(calls) - 1, len(texts) - 1)]

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        calls.append(list(messages))
        return ModelResponse(parts=[TextPart(pick())])

    async def stream(messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        calls.append(list(messages))
        yield pick()

    return FunctionModel(respond, stream_function=stream), calls


def message_text(messages: list[ModelMessage]) -> str:
    parts: list[str] = []
    for message in messages:
        for part in message.parts:
            content = getattr(part, "content", None)
            if isinstance(content, str):
                parts.append(content)
    return "\n".join(parts)


async def run(model: FunctionModel) -> TailorOutput:
    result = await tailor_agent.run(PROMPT, model=model, deps=DEPS)
    return result.output


def test_output_retries_is_two() -> None:
    assert OUTPUT_RETRIES == 2


async def test_valid_output_first_time() -> None:
    model, calls = scripted(valid_json())
    output = await run(model)
    assert len(calls) == 1
    assert output.headline == HEADLINES[0]
    assert len(summary_text(output).split()) == 65


async def test_short_summary_corrected_on_retry() -> None:
    short = output_json([sentence(words(20, "alpha"), (1,)), sentence(words(25, "beta"), (2,))])
    fixed = output_json([sentence(words(36, "alpha"), (1,)), sentence(words(36, "beta"), (2,))])
    model, calls = scripted(short, fixed)
    output = await run(model)
    assert len(calls) == 2
    assert len(summary_text(output).split()) == 72


async def test_always_too_long_fails_after_three_attempts() -> None:
    long = output_json([sentence(words(46, "alpha"), (1,)), sentence(words(45, "beta"), (2,))])
    model, calls = scripted(long)
    with pytest.raises(UnexpectedModelBehavior):
        await run(model)
    assert len(calls) == OUTPUT_RETRIES + 1


async def test_unevidenced_sentence_corrected() -> None:
    bad = output_json(
        [sentence(words(35, "alpha"), (1,)), sentence(words(30, "beta"), (2,), ("exp-999",))]
    )
    model, calls = scripted(bad, valid_json())
    output = await run(model)
    assert len(calls) == 2
    assert output.sentences[1].evidence_ids == ["exp-1"]


async def test_unevidenced_sentence_persisting_fails() -> None:
    bad = output_json(
        [sentence(words(35, "alpha"), (1,)), sentence(words(30, "beta"), (2,), ("exp-999",))]
    )
    model, calls = scripted(bad)
    with pytest.raises(UnexpectedModelBehavior):
        await run(model)
    assert len(calls) == OUTPUT_RETRIES + 1


async def test_unknown_id_next_to_valid_accepted_on_last_attempt() -> None:
    mixed = output_json(
        [
            sentence(words(35, "alpha"), (1,)),
            sentence(words(30, "beta"), (2,), ("exp-1", "exp-999")),
        ]
    )
    model, calls = scripted(mixed)
    output = await run(model)
    assert len(calls) == OUTPUT_RETRIES + 1
    assert output.sentences[1].evidence_ids == ["exp-1", "exp-999"]


async def test_invented_headline_corrected() -> None:
    invented = output_json(
        [sentence(words(35, "alpha"), (1,)), sentence(words(30, "beta"), (2,))],
        headline="Chief AI Visionary",
    )
    model, calls = scripted(invented, valid_json())
    output = await run(model)
    assert len(calls) == 2
    assert output.headline == HEADLINES[0]


async def test_retry_message_lists_measured_counts_and_ids() -> None:
    too_long = output_json(
        [
            sentence(words(46, "alpha"), (9,), ("exp-1", "exp-999")),
            sentence(words(45, "beta"), (2,)),
        ]
    )
    model, calls = scripted(too_long, valid_json())
    await run(model)
    assert len(calls) == 2
    retry_text = message_text(calls[1])
    assert "91 words" in retry_text
    assert "characters" in retry_text
    assert "exp-999" in retry_text
    assert "R9" in retry_text


async def test_prompted_agent_corrects_short_summary() -> None:
    short = output_json([sentence(words(20, "alpha"), (1,)), sentence(words(25, "beta"), (2,))])
    fixed = output_json([sentence(words(36, "alpha"), (1,)), sentence(words(36, "beta"), (2,))])
    texts = [short, fixed]
    calls: list[ModelMessage] = []
    instructions: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        calls.append(messages[0])
        instructions.append(info.instructions or "")
        return ModelResponse(parts=[TextPart(texts[min(len(calls) - 1, len(texts) - 1)])])

    result = await tailor_agent_for("prompted").run(PROMPT, model=FunctionModel(respond), deps=DEPS)
    assert len(calls) == 2
    assert len(summary_text(result.output).split()) == 72
    assert '"sentences"' in instructions[0]


def test_agent_for_mode_returns_matching_output_type() -> None:
    assert tailor_agent_for("native") is tailor_agent
    assert isinstance(tailor_agent_for("native").output_type, NativeOutput)
    assert isinstance(tailor_agent_for("prompted").output_type, PromptedOutput)
