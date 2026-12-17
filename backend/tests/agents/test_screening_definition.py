import math
import uuid
from datetime import UTC, datetime
from typing import Any

from app.agents.registry import AgentEvent, AgentRunContext
from app.agents.screening.definition import JobScreeningAgent
from app.agents.screening.schemas import ScreeningResult
from app.core.settings import Settings
from app.profile import EvidenceIndex, load_profile
from app.profile.cv import CvAssets

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)

POSTING_TEXT = "We need a backend engineer with Python and PostgreSQL experience for our team."


def agent(settings: Settings, group_cost: int = 1) -> JobScreeningAgent:
    return JobScreeningAgent(
        settings.model_copy(update={"credits_screening_group_cost": group_cost}),
        PROFILE,
        INDEX,
        CvAssets(),
    )


def screening_input(count: int, labels: list[str] | None = None) -> dict[str, Any]:
    labels = labels or [""] * count
    return {
        "postings": [
            {"text": f"Posting {index}. {POSTING_TEXT}", "label": labels[index - 1]}
            for index in range(1, count + 1)
        ]
    }


def _costs(subject: JobScreeningAgent, counts: range) -> list[int]:
    return [
        subject.credit_cost_for(subject.input_model.model_validate(screening_input(n)))
        for n in counts
    ]


def test_cost_per_started_group_of_three(settings: Settings) -> None:
    one = agent(settings, group_cost=1)
    assert _costs(one, range(1, 7)) == [1, 1, 1, 2, 2, 2]
    two = agent(settings, group_cost=2)
    assert _costs(two, range(1, 7)) == [2, 2, 2, 4, 4, 4]


def test_costs_per_kind(settings: Settings) -> None:
    subject = agent(settings, group_cost=2)
    for count in range(1, 7):
        validated = subject.input_model.model_validate(screening_input(count))
        assert subject.credit_cost_for(validated) == 2 * math.ceil(count / 3)

    tailor = subject.input_model.model_validate(
        {"kind": "tailor", "source_run_id": str(uuid.uuid4()), "posting_index": 1}
    )
    assert subject.credit_cost_for(tailor) == settings.credits_tailor_cost

    render_cv = subject.input_model.model_validate(
        {
            "kind": "render_cv",
            "source_run_id": str(uuid.uuid4()),
            "summary": "A grounded summary that fits the CV limits.",
            "headline": PROFILE.headline_options[0],
        }
    )
    assert subject.credit_cost_for(render_cv) == 0
    assert dict(subject.action_costs) == {"tailor": settings.credits_tailor_cost, "render_cv": 0}


def test_conversation_titles(settings: Settings) -> None:
    subject = agent(settings)
    labelled = subject.input_model.model_validate(
        screening_input(3, labels=["Acme AI Engineer", "", ""])
    )
    assert subject.conversation_title(labelled) == "Screening · Acme AI Engineer (+2 more)"

    single = subject.input_model.model_validate(screening_input(1, labels=["Acme AI Engineer"]))
    assert subject.conversation_title(single) == "Screening · Acme AI Engineer"

    plural = subject.input_model.model_validate(screening_input(2))
    assert subject.conversation_title(plural) == "Screening · 2 postings"

    one = subject.input_model.model_validate(screening_input(1))
    assert subject.conversation_title(one) == "Screening · 1 posting"

    # Only the first posting's label is considered.
    later = subject.input_model.model_validate(screening_input(3, labels=["", "Beta", "Gamma"]))
    assert subject.conversation_title(later) == "Screening · 3 postings"
    # Truncation to 120 characters is the modules' job, not the agent's.
    long = subject.input_model.model_validate(screening_input(1, labels=["L" * 200]))
    assert len(subject.conversation_title(long)) > 120


async def test_execute_offline(settings: Settings) -> None:
    subject = agent(settings)
    data = screening_input(2, labels=["First role", "Second role"])
    events: list[AgentEvent] = []

    async def emit(event: AgentEvent) -> None:
        events.append(event)

    ctx = AgentRunContext(run_id="run-1", settings=settings, emit=emit)
    result = await subject.execute(subject.input_model.model_validate(data), ctx)

    assert result.artifact is not None
    html = result.artifact.data.decode("utf-8")
    assert "First role" in html
    assert "Second role" in html
    today = datetime.now(UTC).date().isoformat()
    assert result.artifact.filename_hint == f"screening-2-postings-{today}"
    assert isinstance(result.output, ScreeningResult)
    assert len(result.output.postings) == 2

    progress = [event for event in events if event.type == "progress"]
    assert progress[-1].data["summary"] == result.summary
    lines = result.summary.split("\n")
    # Each progress line is its own markdown paragraph; the ranked list follows a blank line.
    assert len(lines) == 6
    assert lines[0].startswith("Analysed ")
    assert lines[1] == ""
    assert lines[2].startswith("Analysed ")
    assert lines[3] == ""
    assert lines[4].startswith("1. ")
    assert lines[5].startswith("2. ")


async def test_offline_run_ranks_the_stronger_posting_first(settings: Settings) -> None:
    subject = agent(settings)
    data = {
        "postings": [
            {
                "label": "Weak",
                "text": "An office role that needs Rust and Go and nothing else at all.",
            },
            {
                "label": "Strong",
                "text": POSTING_TEXT,
            },
        ]
    }
    ctx = AgentRunContext(run_id="run-2", settings=settings)
    result = await subject.execute(subject.input_model.model_validate(data), ctx)
    assert isinstance(result.output, ScreeningResult)
    assert [posting.name for posting in result.output.postings] == ["Strong", "Weak"]
    assert [posting.rank for posting in result.output.postings] == [1, 2]


async def test_execute_offline_adds_screening_part(settings: Settings) -> None:
    subject = agent(settings)
    data = {
        "postings": [
            {
                "label": "Weak",
                "text": "An office role that needs Rust and Go and nothing else at all.",
            },
            {"label": "Strong", "text": POSTING_TEXT},
        ]
    }
    ctx = AgentRunContext(run_id="run-part", settings=settings)
    result = await subject.execute(subject.input_model.model_validate(data), ctx)

    assert isinstance(result.output, ScreeningResult)
    assert [part.name for part in result.parts] == ["screening"]
    payload = result.parts[0].data
    assert payload["run_id"] == "run-part"
    assert payload["postings"] == [
        {
            "index": posting.index,
            "name": posting.name,
            "score": posting.score,
            "rank": posting.rank,
        }
        for posting in result.output.postings
    ]
    assert [item["rank"] for item in payload["postings"]] == [1, 2]
    assert [item["name"] for item in payload["postings"]] == ["Strong", "Weak"]
