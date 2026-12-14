import pytest
from pydantic import ValidationError

from app.agents.screening.schemas import (
    Posting,
    PostingAnalysis,
    screening_input_model,
)


def _posting(text: str = "x" * 60) -> dict[str, str]:
    return {"text": text}


def _requirement(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "requirement": "Python",
        "priority": "must_have",
        "status": "met",
        "evidence_ids": ["exp-1"],
        "explanation": "Used at Acme.",
    }
    data.update(overrides)
    return data


def test_input_cap_enforced() -> None:
    model = screening_input_model(2)
    with pytest.raises(ValidationError):
        model.model_validate({"postings": [_posting() for _ in range(3)]})


def test_empty_postings_rejected() -> None:
    with pytest.raises(ValidationError):
        screening_input_model(6).model_validate({"postings": []})


@pytest.mark.parametrize("length", [49, 20001])
def test_posting_text_limits(length: int) -> None:
    with pytest.raises(ValidationError):
        Posting.model_validate({"text": "x" * length})


def test_label_and_context_limits() -> None:
    with pytest.raises(ValidationError):
        Posting.model_validate({"text": "x" * 60, "label": "l" * 201})
    with pytest.raises(ValidationError):
        screening_input_model(6).model_validate(
            {"postings": [_posting()], "context": "c" * 4001}
        )


def test_json_schema_has_max_items() -> None:
    schema = screening_input_model(5).model_json_schema()
    assert schema["properties"]["postings"]["maxItems"] == 5


def test_analysis_rejects_extra_score_field() -> None:
    with pytest.raises(ValidationError):
        PostingAnalysis.model_validate(
            {
                "summary": "Needs a backend engineer.",
                "requirements": [_requirement()],
                "score": 80,
            }
        )


def test_analysis_requires_one_requirement() -> None:
    with pytest.raises(ValidationError):
        PostingAnalysis.model_validate({"summary": "Needs a backend engineer.", "requirements": []})
