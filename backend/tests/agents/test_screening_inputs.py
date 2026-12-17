import uuid

import pytest
from pydantic import ValidationError

from app.agents.screening.inputs import TailorInput, agent_input_model

pytestmark = pytest.mark.unit

OPTIONS = ["AI Engineer", "Backend Engineer"]
MODEL = agent_input_model(6, OPTIONS)
POSTING = "We need a backend engineer with Python and PostgreSQL experience for our team."


def screening_dict(count: int = 1) -> dict[str, object]:
    return {"postings": [{"text": f"Posting {i}. {POSTING}"} for i in range(count)]}


def test_input_without_kind_is_a_screening() -> None:
    parsed = MODEL.model_validate(screening_dict())
    assert parsed.root.kind == "screen"
    assert len(parsed.root.postings) == 1


def test_unknown_kind_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        MODEL.model_validate({**screening_dict(), "kind": "other"})
    assert exc.value.errors()[0]["type"] == "union_tag_invalid"


def test_tailor_input_requires_source_and_index() -> None:
    source = uuid.uuid4()
    parsed = MODEL.model_validate(
        {"kind": "tailor", "source_run_id": str(source), "posting_index": 2}
    )
    assert isinstance(parsed.root, TailorInput)
    assert parsed.root.source_run_id == source
    assert parsed.root.posting_index == 2
    with pytest.raises(ValidationError):
        MODEL.model_validate({"kind": "tailor", "posting_index": 2})
    with pytest.raises(ValidationError):
        MODEL.model_validate({"kind": "tailor", "source_run_id": str(source)})
    with pytest.raises(ValidationError):
        MODEL.model_validate({"kind": "tailor", "source_run_id": str(source), "posting_index": 0})


def words(count: int) -> str:
    return " ".join(["word"] * count)


def render_cv_dict(**overrides: object) -> dict[str, object]:
    return {
        "kind": "render_cv",
        "source_run_id": str(uuid.uuid4()),
        "summary": words(40),
        "headline": OPTIONS[0],
        **overrides,
    }


def test_render_cv_headline_must_be_an_option() -> None:
    assert MODEL.model_validate(render_cv_dict()).root.headline == OPTIONS[0]
    with pytest.raises(ValidationError) as exc:
        MODEL.model_validate(render_cv_dict(headline="Chief AI Visionary"))
    assert any(error["loc"][-1] == "headline" for error in exc.value.errors())


def test_render_cv_summary_max_only() -> None:
    assert MODEL.model_validate(render_cv_dict(summary=words(40))).root.summary == words(40)
    for bad in (words(91), "a" * 651, "   "):
        with pytest.raises(ValidationError) as exc:
            MODEL.model_validate(render_cv_dict(summary=bad))
        assert any(error["loc"][-1] == "summary" for error in exc.value.errors())


def test_schema_exposes_screening_max_items() -> None:
    schema = MODEL.model_json_schema()
    assert schema["$defs"]["ScreeningInput"]["properties"]["postings"]["maxItems"] == 6


def test_schema_headline_enum() -> None:
    schema = MODEL.model_json_schema()
    assert schema["$defs"]["RenderCvInput"]["properties"]["headline"]["enum"] == OPTIONS
