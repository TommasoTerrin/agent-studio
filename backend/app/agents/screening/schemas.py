"""Screening request, model output and code-side grounded result models."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Priority = Literal["must_have", "nice_to_have"]
Status = Literal["met", "partial", "missing"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RequirementAssessment(_Model):
    """One requirement as judged by the model: no score, percentage or rank exists here."""

    requirement: str = Field(min_length=1, max_length=300)
    priority: Priority
    status: Status
    evidence_ids: list[str] = Field(default_factory=list[str], max_length=6)
    explanation: str = Field(min_length=1, max_length=600)


class PostingAnalysis(_Model):
    role_title: str | None = Field(default=None, max_length=200)
    company: str | None = Field(default=None, max_length=200)
    summary: str = Field(min_length=1, max_length=800)
    requirements: list[RequirementAssessment] = Field(min_length=1, max_length=25)


class GroundedRequirement(_Model):
    """A requirement after code grounding: unknown ids dropped and unevidenced claims flagged."""

    requirement: str
    priority: Priority
    status: Status
    original_status: Status
    evidence_ids: list[str]
    dropped_ids: list[str]
    unverified: bool
    explanation: str


class KeywordCoverage(_Model):
    covered: list[str]
    missing: list[str]
    percent: int | None


class GroundedPosting(_Model):
    """A posting with code-computed score, keyword coverage and rank (0 until ranked)."""

    index: int = Field(ge=1)
    name: str
    role_title: str | None = None
    company: str | None = None
    summary: str
    requirements: list[GroundedRequirement]
    score: int = Field(ge=0, le=100)
    must_have_met: int = Field(ge=0)
    must_have_total: int = Field(ge=0)
    missing_must_haves: list[str]
    keywords: KeywordCoverage
    rank: int = Field(default=0, ge=0)


class ScreeningResult(_Model):
    """The persisted run output: grounded postings in rank order, each carrying its rank."""

    postings: list[GroundedPosting]
