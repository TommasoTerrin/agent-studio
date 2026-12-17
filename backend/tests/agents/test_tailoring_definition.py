import uuid
from datetime import UTC, datetime
from html import escape as html_escape
from pathlib import Path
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
from app.agents.screening.tailoring.schemas import SummaryProposal, TailoredCv, TailorOutput
from app.core.settings import Settings
from app.modules.artifacts.service import artifact_filename
from app.profile import EvidenceIndex, Profile, load_profile
from app.profile.cv import CvAssets

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
STRONG = "We need a backend engineer with Python and PostgreSQL experience for our team."
WEAK = "An office role that needs Rust and Go and nothing else at all."


def agent(settings: Settings) -> JobScreeningAgent:
    return JobScreeningAgent(settings, PROFILE, INDEX, CvAssets())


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


def render_cv_input(
    subject: JobScreeningAgent,
    *,
    summary: str,
    headline: str | None = None,
) -> Any:
    return subject.input_model.model_validate(
        {
            "kind": "render_cv",
            "source_run_id": str(uuid.uuid4()),
            "summary": summary,
            "headline": PROFILE.headline_options[0] if headline is None else headline,
        }
    )


async def tailor_source(settings: Settings) -> tuple[SourceRun, SummaryProposal]:
    subject = agent(settings)
    screening, _ = await screening_source(settings)
    result = await subject.execute(
        tailor_input(subject, 2),
        AgentRunContext(run_id="tailor-run", settings=settings, source=screening),
    )
    proposal = result.output
    assert isinstance(proposal, SummaryProposal)
    source = SourceRun(run_id="tailor-run", input={}, output=proposal.model_dump(mode="json"))
    return source, proposal


def manual_proposal_source(posting_name: str) -> SourceRun:
    summary = "A grounded summary that fits the CV limits."
    proposal = SummaryProposal.model_validate(
        {
            "source_run_id": "screen-run",
            "posting_index": 1,
            "posting_name": posting_name,
            "posting_score": 80,
            "headline": PROFILE.headline_options[0],
            "headline_options": PROFILE.headline_options,
            "summary": summary,
            "word_count": len(summary.split()),
            "sentences": [],
        }
    )
    return SourceRun(run_id="tailor-run", input={}, output=proposal.model_dump(mode="json"))


async def test_render_cv_uses_submitted_summary_and_headline(settings: Settings) -> None:
    subject = agent(settings)
    source, _proposal = await tailor_source(settings)
    submitted = "Hand edited summary text chosen by the candidate before creating the CV."
    headline = PROFILE.headline_options[1]
    events: list[AgentEvent] = []

    async def emit(event: AgentEvent) -> None:
        events.append(event)

    ctx = AgentRunContext(run_id="render-run", settings=settings, emit=emit, source=source)
    result = await subject.execute(
        render_cv_input(subject, summary=submitted, headline=headline), ctx
    )

    output = result.output
    assert isinstance(output, TailoredCv)
    assert output.source_run_id == "tailor-run"
    assert output.posting_index == 2
    assert output.posting_name == "Strong"
    assert output.summary == submitted
    assert output.headline == headline
    assert result.artifact is not None
    assert result.artifact.mime == "text/html"
    assert result.artifact.title == "CV · Strong"
    html = result.artifact.data.decode("utf-8")
    assert submitted in html
    assert html_escape(headline) in html
    assert result.model_name == "none"
    assert "duration_ms" in result.usage
    assert result.summary == "Tailored CV for Strong is ready."
    progress = [event for event in events if event.type == "progress"]
    assert progress[-1].data["summary"] == result.summary


async def test_render_cv_edited_and_accepted_get_same_title(settings: Settings) -> None:
    subject = agent(settings)
    source, proposal = await tailor_source(settings)
    ctx = AgentRunContext(run_id="render-run", settings=settings, source=source)

    accepted = await subject.execute(
        render_cv_input(subject, summary=proposal.summary, headline=proposal.headline), ctx
    )
    words = proposal.summary.split()
    edited_summary = " ".join([*words[:-1], "today."])
    edited = await subject.execute(
        render_cv_input(subject, summary=edited_summary, headline=PROFILE.headline_options[1]),
        ctx,
    )

    assert accepted.artifact is not None
    assert edited.artifact is not None
    assert accepted.artifact.title == edited.artifact.title == "CV · Strong"
    assert accepted.artifact.filename_hint == edited.artifact.filename_hint
    assert accepted.summary == edited.summary == "Tailored CV for Strong is ready."
    accepted_output = accepted.output
    edited_output = edited.output
    assert isinstance(accepted_output, TailoredCv)
    assert isinstance(edited_output, TailoredCv)
    assert accepted_output.summary == proposal.summary
    assert edited_output.summary == edited_summary
    assert accepted_output.headline == proposal.headline
    assert edited_output.headline == PROFILE.headline_options[1]


async def test_render_cv_filename_hint(settings: Settings) -> None:
    subject = agent(settings)
    source = manual_proposal_source("Acme - AI Engineer")
    ctx = AgentRunContext(run_id="render-run", settings=settings, source=source)

    result = await subject.execute(
        render_cv_input(subject, summary="A grounded summary for the CV."), ctx
    )

    assert result.artifact is not None
    today = datetime.now(UTC).date().isoformat()
    assert result.artifact.filename_hint == f"cv Acme - AI Engineer {today}"
    assert artifact_filename(result.artifact.filename_hint) == f"cv-acme-ai-engineer-{today}.html"
    assert (
        artifact_filename("cv acme - ai engineer 2026-12-20")
        == "cv-acme-ai-engineer-2026-12-20.html"
    )


def private_profile() -> Profile:
    data = PROFILE.model_dump()
    data["metadata"] = {"synthetic": False, "public": False, "version": 2}
    return Profile.model_validate(data)


def public_profile() -> Profile:
    paths = sorted(Path("profiles").glob("*.public.yaml"))
    assert paths, "no committed public profile"
    return load_profile(paths[0])


def test_requires_admin_only_for_private_profile_render(settings: Settings) -> None:
    private = private_profile()
    private_agent = JobScreeningAgent(
        settings, private, EvidenceIndex.from_profile(private), CvAssets()
    )
    render_input = private_agent.input_model.model_validate(
        {
            "kind": "render_cv",
            "source_run_id": str(uuid.uuid4()),
            "summary": "A grounded summary for the CV.",
            "headline": private.headline_options[0],
        }
    )
    assert private_agent.requires_admin(render_input) is True
    tailor = private_agent.input_model.model_validate(
        {"kind": "tailor", "source_run_id": str(uuid.uuid4()), "posting_index": 1}
    )
    assert private_agent.requires_admin(tailor) is False

    synthetic = agent(settings)
    assert synthetic.requires_admin(render_cv_input(synthetic, summary="Summary text.")) is False

    public = public_profile()
    public_agent = JobScreeningAgent(
        settings, public, EvidenceIndex.from_profile(public), CvAssets()
    )
    public_render = public_agent.input_model.model_validate(
        {
            "kind": "render_cv",
            "source_run_id": str(uuid.uuid4()),
            "summary": "A grounded summary for the CV.",
            "headline": public.headline_options[0],
        }
    )
    assert public_agent.requires_admin(public_render) is False


async def test_render_cv_makes_no_model_call(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("Create CV must not call the model")

    monkeypatch.setattr("app.agents.screening.definition.build_model", explode)
    subject = agent(settings)
    source = manual_proposal_source("Acme - AI Engineer")
    ctx = AgentRunContext(run_id="render-run", settings=settings, source=source)

    result = await subject.execute(
        render_cv_input(subject, summary="A grounded summary for the CV."), ctx
    )

    assert result.artifact is not None
    assert isinstance(result.output, TailoredCv)
