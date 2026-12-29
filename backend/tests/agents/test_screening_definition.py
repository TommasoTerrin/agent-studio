import asyncio
import json
import math
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import ValidationError
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents.model_factory import BuiltModel, last_user_prompt
from app.agents.registry import AgentEvent, AgentRunContext
from app.agents.screening import definition
from app.agents.screening.definition import JobScreeningAgent
from app.agents.screening.offline import make_test_analysis
from app.agents.screening.schemas import ScreeningResult
from app.core.settings import Settings
from app.profile import load_profile
from app.profile.store import ProfileStore
from app.profile.yaml_io import load_yaml_text, to_plain

PROFILE = load_profile("profiles/example.synthetic.yaml")
STORE = ProfileStore.from_profile(PROFILE)

POSTING_TEXT = "We need a backend engineer with Python and PostgreSQL experience for our team."


def agent(settings: Settings, group_cost: int = 1) -> JobScreeningAgent:
    return JobScreeningAgent(
        settings.model_copy(update={"credits_screening_group_cost": group_cost}),
        STORE,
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


def _synthetic_data() -> dict[str, Any]:
    text = Path("profiles/example.synthetic.yaml").read_text(encoding="utf-8")
    return cast("dict[str, Any]", to_plain(load_yaml_text(text)))


def _profile_file(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "profile.yaml"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_input_model_follows_headline_options_after_reload(
    settings: Settings, tmp_path: Path
) -> None:
    data = _synthetic_data()
    store = ProfileStore.load(_profile_file(tmp_path, data))
    subject = JobScreeningAgent(settings, store)
    before = subject.input_model
    old_option = data["headline_options"][0]

    def render_input(headline: str) -> dict[str, Any]:
        return {
            "kind": "render_cv",
            "source_run_id": str(uuid.uuid4()),
            "summary": "A grounded summary for the CV.",
            "headline": headline,
        }

    validated = before.model_validate(render_input(old_option))
    assert validated.root.headline == old_option

    data["headline_options"] = ["Staff Engineer"]
    data["identity"]["headline"] = "Staff Engineer"
    _profile_file(tmp_path, data)
    store.reload()

    after = subject.input_model
    assert after is not before
    fresh = after.model_validate(render_input("Staff Engineer"))
    assert fresh.root.headline == "Staff Engineer"
    with pytest.raises(ValidationError):
        after.model_validate(render_input(old_option))


async def test_execute_uses_the_snapshot_it_started_with(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = _synthetic_data()
    data["experience"][0]["description"] = "Built Python services."
    path = _profile_file(tmp_path, data)
    store = ProfileStore.load(path)
    subject = JobScreeningAgent(settings, store)
    pinned = store.current.profile
    old_org = data["experience"][0]["org"]

    started = asyncio.Event()
    gate = asyncio.Event()

    def analysis_prompt(messages: list[ModelMessage]) -> str:
        return make_test_analysis(pinned, last_user_prompt(messages)).model_dump_json()

    async def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        started.set()
        await gate.wait()
        return ModelResponse(parts=[TextPart(analysis_prompt(messages))])

    async def stream(messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        started.set()
        await gate.wait()
        yield analysis_prompt(messages)

    model = FunctionModel(respond, stream_function=stream)

    def build(_settings: object, _offline: object = None) -> BuiltModel:
        return BuiltModel(model, None, "native")

    monkeypatch.setattr(definition, "build_model", build)

    validated = subject.input_model.model_validate(screening_input(1, labels=["Python role"]))
    ctx = AgentRunContext(run_id="run-snapshot", settings=settings)
    task = asyncio.create_task(subject.execute(validated, ctx))
    await asyncio.wait_for(started.wait(), timeout=5)

    data["experience"][0]["org"] = "NewCo"
    data["experience"][0]["role"] = "Staff Engineer"
    _profile_file(tmp_path, data)
    store.reload()
    gate.set()
    result = await task

    assert result.artifact is not None
    html = result.artifact.data.decode("utf-8")
    assert old_org in html
    assert "NewCo" not in html
    assert store.current.profile.experience[0].org == "NewCo"
