"""Input brief and structured report of the Prospect Generator.

Field order of `ProspectReport` matters: `opportunity_summary` comes first so streamed
partial outputs show text early. There are deliberately no numeric score fields.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProspectBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(min_length=1, max_length=200)
    company_context: str = Field(default="", max_length=8000)
    role_title: str = Field(min_length=1, max_length=200)
    job_description: str = Field(min_length=50, max_length=20000)
    additional_instructions: str = Field(default="", max_length=2000)


class _Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RequirementMatch(_Output):
    requirement: str = Field(min_length=1, max_length=300)
    strength: Literal["strong", "partial"]
    explanation: str = Field(min_length=1, max_length=800)
    evidence_ids: list[str] = Field(min_length=1, max_length=8)


class Gap(_Output):
    requirement: str = Field(min_length=1, max_length=300)
    explanation: str = Field(min_length=1, max_length=800)
    mitigation: str | None = Field(default=None, max_length=600)


class Recommendation(_Output):
    level: Literal["strong_fit", "good_fit", "partial_fit", "weak_fit"]
    rationale: str = Field(min_length=1, max_length=1000)


class ProspectReport(_Output):
    opportunity_summary: str = Field(min_length=1, max_length=1500)
    # Short BCP 47 code of the language the document is written in (e.g. "en", "it").
    # Deliberately lenient here: the renderer falls back to "en" for an invalid code.
    language: str = Field(default="en", max_length=35)
    candidate_headline: str = Field(min_length=1, max_length=300)
    matches: list[RequirementMatch] = Field(default_factory=list[RequirementMatch], max_length=12)
    gaps: list[Gap] = Field(default_factory=list[Gap], max_length=10)
    relevant_experience_ids: list[str] = Field(default_factory=list[str], max_length=6)
    value_proposition: list[str] = Field(min_length=1, max_length=6)
    introduction: str = Field(min_length=1, max_length=2000)
    recommendation: Recommendation
