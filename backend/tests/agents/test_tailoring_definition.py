import uuid
from typing import Any

import pytest
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents.model_factory import OfflineResponder, last_user_prompt
from app.agents.registry import AgentEvent, AgentRunContext, InvalidSourceRun, SourceRun
from app.agents.screening.definition import JobScreeningAgent
from app.agents.screening.schemas import ScreeningResult
from app.agents.screening.tailoring.schemas import SummaryProposal, TailorOutput
from app.core.settings import Settings
from app.profile import EvidenceIndex, load_profile

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
STRONG = "We need a backend engineer with Python and PostgreSQL experience for our team."
WEAK = "An office role that needs Rust and Go and nothing else at all."


def agent(settings: Settings) -> JobScreeningAgent:
    return JobScreeningAgent(settings, PROFILE, INDEX)


def screening_data() -> dict[str, Any]:
    return {
        "postings": [
            {"label": "Weak", "text": WEAK},
            {"label": "Strong", "text": STRONG},
        ]
    }


async def screening_source(settings: Settings) -> tuple[SourceRun, ScreeningResult]:
    subject = agent(settings)
    validated: Any = subject.input_model.model_validate(screening_data())
    result = await subject.execute(
        validated, AgentRunContext(run_id="screen-run", settings=settings)
    )
    output = result.output
    assert isinstance(output, ScreeningResult)
    source = SourceRun(
        run_id="screen-run",
        input=validated.model_dump(mode="json"),
        output=output.model_dump(mode="json"),
    )
    return source, output


def tailor_input(subject: JobScreeningAgent, posting_index: int = 2) -> Any:
    return subject.input_model.model_validate(
        {"kind": "tailor", "source_run_id": str(uuid.uuid4()), "posting_index": posting_index}
    )


def target_postings(screening: ScreeningResult, index: int) -> Any:
    return next(posting for posting in screening.postings if posting.index == index)


def valid_tailor_output() -> str:
    sentences = [
        {"text": " ".join(["alpha"] * 35), "requirement_refs": [], "evidence_ids": ["exp-1"]},
        {"text": " ".join(["beta"] * 30), "requirement_refs": [], "evidence_ids": ["exp-3"]},
    ]
    return TailorOutput.model_validate(
        {"headline": PROFILE.headline_options[0], "sentences": sentences}
    ).model_dump_json()


async def test_check_source_rejects_unknown_posting(settings: Settings) -> None:
    subject = agent(settings)
    source, _ = await screening_source(settings)
    with pytest.raises(InvalidSourceRun):
        subject.check_source(tailor_input(subject, posting_index=3), source)


async def test_check_source_rejects_non_screening_output(settings: Settings) -> None:
    subject = agent(settings)
    source, _ = await screening_source(settings)
    bad_output = SourceRun(run_id=source.run_id, input=source.input, output={"postings": "nope"})
    with pytest.raises(InvalidSourceRun):
        subject.check_source(tailor_input(subject), bad_output)
    bad_input = SourceRun(run_id=source.run_id, input={"kind": "tailor"}, output=source.output)
    with pytest.raises(InvalidSourceRun):
        subject.check_source(tailor_input(subject), bad_input)


async def test_check_source_accepts_screening_stored_without_kind(settings: Settings) -> None:
    subject = agent(settings)
    source, _ = await screening_source(settings)
    stored = {key: value for key, value in source.input.items() if key != "kind"}
    assert "kind" not in stored
    stored_source = SourceRun(run_id=source.run_id, input=stored, output=source.output)
    subject.check_source(tailor_input(subject), stored_source)


async def test_execute_offline_tailor(settings: Settings) -> None:
    subject = agent(settings)
    source, screening = await screening_source(settings)
    events: list[AgentEvent] = []

    async def emit(event: AgentEvent) -> None:
        events.append(event)

    ctx = AgentRunContext(run_id="tailor-run", settings=settings, emit=emit, source=source)
    result = await subject.execute(tailor_input(subject, 2), ctx)

    assert result.artifact is None
    proposal = result.output
    assert isinstance(proposal, SummaryProposal)
    assert proposal.source_run_id == "screen-run"
    assert proposal.posting_index == 2
    target = target_postings(screening, 2)
    assert proposal.posting_name == target.name == "Strong"
    assert proposal.posting_score == target.score
    assert 60 <= proposal.word_count <= 90
    assert proposal.headline in PROFILE.headline_options

    progress = [event for event in events if event.type == "progress"]
    assert progress[-1].data["summary"] == result.summary
    assert result.summary.startswith("Proposed summary for Strong: ")
    assert f"{proposal.word_count} words" in result.summary
    assert result.summary.endswith("then create the CV.")

    assert [part.name for part in result.parts] == ["summary-proposal"]
    part = result.parts[0].data
    assert part["run_id"] == "tailor-run"
    dumped = proposal.model_dump(mode="json")
    for key in (
        "source_run_id",
        "posting_index",
        "posting_name",
        "posting_score",
        "headline",
        "headline_options",
        "summary",
        "word_count",
        "sentences",
    ):
        assert part[key] == dumped[key]
    # The why table: per sentence the requirements and evidence it cites.
    sentences = part["sentences"]
    assert sentences
    assert any(sentence["requirements"] for sentence in sentences)
    assert any(sentence["evidence"] for sentence in sentences)
    assert set(sentences[0]["evidence"][0]) == {"id", "kind", "label"}
    assert result.model_name == settings.agent_model
    assert "duration_ms" in result.usage


async def test_requirements_taken_from_source_not_reanalysed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    subject = agent(settings)
    source, screening = await screening_source(settings)
    captured: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        captured.append(last_user_prompt(messages))
        return ModelResponse(parts=[TextPart(valid_tailor_output())])

    model = FunctionModel(respond)

    def build_model_patched(
        _settings: Settings, _offline: OfflineResponder | None = None
    ) -> tuple[Model, None]:
        return model, None

    monkeypatch.setattr("app.agents.screening.definition.build_model", build_model_patched)
    ctx = AgentRunContext(run_id="tailor-run", settings=settings, source=source)
    result = await subject.execute(tailor_input(subject, 2), ctx)

    assert len(captured) == 1
    prompt = captured[0]
    target = target_postings(screening, 2)
    for number, requirement in enumerate(target.requirements, start=1):
        line = (
            f"R{number} | {requirement.priority} | {requirement.status} | {requirement.requirement}"
        )
        assert line in prompt
    assert STRONG in prompt
    assert "keyword" not in prompt.lower()
    assert isinstance(result.output, SummaryProposal)
    assert result.output.posting_name == target.name
