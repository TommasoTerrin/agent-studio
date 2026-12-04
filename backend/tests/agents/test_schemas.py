from typing import Any

import pytest
from pydantic import ValidationError

from app.agents.prospect.schemas import ProspectBrief, ProspectReport

pytestmark = pytest.mark.unit

JD = "We need a backend engineer with Python and PostgreSQL experience for our platform."


def brief(**over: object) -> dict[str, object]:
    return {"company_name": "Acme", "role_title": "Engineer", "job_description": JD} | over


def report(**over: Any) -> dict[str, Any]:
    return {
        "opportunity_summary": "A backend role.",
        "candidate_headline": "Backend engineer",
        "matches": [
            {
                "requirement": "Python",
                "strength": "strong",
                "explanation": "Years of Python.",
                "evidence_ids": ["exp-1"],
            }
        ],
        "gaps": [{"requirement": "Rust", "explanation": "No Rust experience."}],
        "relevant_experience_ids": ["exp-1"],
        "value_proposition": ["Reliable services"],
        "introduction": "Hello.",
        "recommendation": {"level": "good_fit", "rationale": "Mostly aligned."},
    } | over


def test_valid_brief_defaults_optional_fields() -> None:
    b = ProspectBrief.model_validate(brief())
    assert b.company_context == ""
    assert b.additional_instructions == ""


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("company_name", ""),
        ("company_name", "x" * 201),
        ("company_context", "x" * 8001),
        ("role_title", ""),
        ("role_title", "x" * 201),
        ("job_description", "x" * 20),
        ("job_description", "x" * 20001),
        ("additional_instructions", "x" * 2001),
    ],
)
def test_brief_limits(field: str, value: str) -> None:
    with pytest.raises(ValidationError) as exc:
        ProspectBrief.model_validate(brief(**{field: value}))
    assert exc.value.errors()[0]["loc"] == (field,)


def test_valid_report() -> None:
    assert ProspectReport.model_validate(report()).recommendation.level == "good_fit"


def test_match_requires_evidence() -> None:
    bad = report(
        matches=[
            {"requirement": "Python", "strength": "strong", "explanation": "x", "evidence_ids": []}
        ]
    )
    with pytest.raises(ValidationError):
        ProspectReport.model_validate(bad)


def test_enums_are_enforced() -> None:
    with pytest.raises(ValidationError):
        ProspectReport.model_validate(report(recommendation={"level": "great", "rationale": "x"}))
    bad = report(
        matches=[
            {"requirement": "a", "strength": "weak", "explanation": "x", "evidence_ids": ["a"]}
        ]
    )
    with pytest.raises(ValidationError):
        ProspectReport.model_validate(bad)


def test_numeric_scores_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ProspectReport.model_validate(report(score=87))


def test_schema_has_no_score_fields() -> None:
    schema = str(ProspectReport.model_json_schema()).lower()
    assert "score" not in schema
    assert "percent" not in schema


def test_opportunity_summary_is_first_field() -> None:
    assert next(iter(ProspectReport.model_fields)) == "opportunity_summary"
