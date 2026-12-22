from collections.abc import AsyncIterator

import pytest
from pydantic_ai import ModelResponse, NativeOutput, PromptedOutput, TextPart, models
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents.cv_editor.agent import (
    OUTPUT_RETRIES,
    RewriteDeps,
    rewrite_agent,
    rewrite_agent_for,
)
from app.agents.cv_editor.grounding import check_rewrite
from app.agents.cv_editor.offline import make_test_rewrite
from app.agents.cv_editor.prompt import build_rewrite_prompt, target_view
from app.agents.cv_editor.runner import propose
from app.agents.cv_editor.schemas import (
    ExperienceTarget,
    ProjectTarget,
    RewriteOutput,
    SummaryTarget,
    Target,
    rewrite_text,
)
from app.agents.model_factory import BuiltModel, build_model
from app.agents.registry import AgentExecutionError
from app.core.settings import Settings
from app.profile import load_profile

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
EXP_2 = ExperienceTarget(type="experience", id="exp-2")
VIEW = target_view(PROFILE, EXP_2)
DEPS = RewriteDeps(
    allowed_ids=VIEW.allowed_ids,
    limits=VIEW.limits,
    source_text=VIEW.source_text,
)
PROMPT = build_rewrite_prompt(PROFILE, EXP_2, None)
SETTINGS = Settings(  # pyright: ignore[reportCallIssue]
    _env_file=None,  # pyright: ignore[reportCallIssue]
    environment="test",
    agent_model="test",
    jwt_secret_key="test-jwt-secret",  # pyright: ignore[reportArgumentType]
    postgres_password="test-db-password",  # pyright: ignore[reportArgumentType]
)


def sentence(text: str, *ids: str) -> dict[str, object]:
    return {"text": text, "evidence_ids": list(ids)}


def output_json(*sentences: dict[str, object]) -> str:
    return RewriteOutput.model_validate({"sentences": list(sentences)}).model_dump_json()


VALID = output_json(
    sentence(
        "Cut p95 latency of the tracking API by 60% through PostgreSQL index tuning.",
        "exp-2.d1",
    )
)
# 33 appears nowhere in exp-2's own facts: the model invented the figure.
INVENTED = output_json(
    sentence("Cut PostgreSQL query costs by 33% for the route planning API.", "exp-2.d1")
)
FOREIGN = output_json(
    sentence("Shipped LLM-powered document tools with schema-validated outputs.", "exp-3.d1")
)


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


async def run(model: FunctionModel) -> RewriteOutput:
    result = await rewrite_agent.run(PROMPT, model=model, deps=DEPS)
    return result.output


def test_output_retries_is_two() -> None:
    assert OUTPUT_RETRIES == 2


async def test_valid_output_first_time() -> None:
    model, calls = scripted(VALID)
    output = await run(model)
    assert len(calls) == 1
    assert rewrite_text(output) == (
        "Cut p95 latency of the tracking API by 60% through PostgreSQL index tuning."
    )


async def test_retry_on_invented_number_then_success() -> None:
    model, calls = scripted(INVENTED, VALID)
    output = await run(model)
    assert len(calls) == 2
    assert "33%" not in rewrite_text(output)
    assert "33%" in message_text(calls[1])
    assert output.sentences[0].evidence_ids == ["exp-2.d1"]


async def test_foreign_id_sentence_is_sent_back() -> None:
    model, calls = scripted(FOREIGN, VALID)
    output = await run(model)
    assert len(calls) == 2
    assert "exp-3.d1" in message_text(calls[1])
    assert output.sentences[0].evidence_ids == ["exp-2.d1"]


async def test_gives_up_after_three_attempts_with_agent_output_invalid() -> None:
    model, calls = scripted(INVENTED)
    with pytest.raises(UnexpectedModelBehavior):
        await run(model)
    assert len(calls) == OUTPUT_RETRIES + 1

    model, calls = scripted(INVENTED)
    with pytest.raises(AgentExecutionError) as caught:
        await propose(PROMPT, DEPS, BuiltModel(model, None, "native"), 30)
    assert caught.value.code == "agent_output_invalid"
    assert len(calls) == OUTPUT_RETRIES + 1


async def test_unknown_id_next_to_own_is_accepted_on_last_attempt() -> None:
    mixed = output_json(
        sentence(
            "Cut p95 latency of the shipment-tracking API by 60% through PostgreSQL tuning.",
            "exp-2.d1",
            "exp-999",
        )
    )
    model, calls = scripted(mixed)
    output = await run(model)
    assert len(calls) == OUTPUT_RETRIES + 1
    assert output.sentences[0].evidence_ids == ["exp-2.d1", "exp-999"]


async def test_prompted_agent_applies_same_rules() -> None:
    texts = [INVENTED, VALID]
    calls: list[ModelMessage] = []
    instructions: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        calls.append(messages[0])
        instructions.append(info.instructions or "")
        return ModelResponse(parts=[TextPart(texts[min(len(calls) - 1, len(texts) - 1)])])

    result = await rewrite_agent_for("prompted").run(
        PROMPT, model=FunctionModel(respond), deps=DEPS
    )
    assert len(calls) == 2
    assert rewrite_text(result.output).startswith("Cut p95 latency")
    assert '"sentences"' in instructions[0]
    assert "exp-3" not in message_text([calls[1]])


def test_agent_for_mode_returns_matching_output_type() -> None:
    assert rewrite_agent_for("native") is rewrite_agent
    assert isinstance(rewrite_agent_for("native").output_type, NativeOutput)
    assert isinstance(rewrite_agent_for("prompted").output_type, PromptedOutput)


def all_targets() -> list[Target]:
    targets: list[Target] = [SummaryTarget()]
    targets += [ExperienceTarget(type="experience", id=e.id) for e in PROFILE.experience]
    targets += [ProjectTarget(type="project", id=p.id) for p in PROFILE.projects]
    return targets


def test_offline_model_is_valid_and_deterministic() -> None:
    for target in all_targets():
        prompt = build_rewrite_prompt(PROFILE, target, None)
        first = make_test_rewrite(prompt)
        second = make_test_rewrite(prompt)
        assert first == second, target
        view = target_view(PROFILE, target)
        problems = check_rewrite(first, view.allowed_ids, view.limits, view.source_text)
        assert problems.hard == [], target
        assert problems.soft == [], target
        assert rewrite_text(first) == " ".join(view.before.split()), target


def test_offline_model_uses_the_item_own_text_only() -> None:
    prompt = build_rewrite_prompt(PROFILE, EXP_2, None)
    output = make_test_rewrite(prompt)
    assert rewrite_text(output) == " ".join(PROFILE.experience[1].description.split())
    assert output.sentences[0].evidence_ids == ["exp-2", "exp-2.d1", "exp-2.d2", "exp-2.d3"]


async def test_no_real_model_request_is_made() -> None:
    assert models.ALLOW_MODEL_REQUESTS is False
    built = build_model(SETTINGS, make_test_rewrite)
    assert built.output_mode == "native"
    assert built.model.model_name == "test"
    run = await propose(PROMPT, DEPS, built, 30)
    assert rewrite_text(run.output) == " ".join(PROFILE.experience[1].description.split())
    assert run.usage["requests"] == 1
    assert run.duration_ms >= 0
