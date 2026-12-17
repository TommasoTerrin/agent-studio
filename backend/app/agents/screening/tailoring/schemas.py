"""Model output of a tailoring call and the code-side grounded proposal models."""

from pydantic import BaseModel, ConfigDict, Field

from app.agents.screening.schemas import Priority, Status
from app.profile.evidence import EvidenceKind


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProposedSentence(_Model):
    """One summary sentence as the model proposes it: no score or count exists here."""

    text: str = Field(min_length=1, max_length=400)
    # R numbers of the posting requirements this sentence addresses (1-based).
    requirement_refs: list[int] = Field(default_factory=list[int], max_length=6)
    evidence_ids: list[str] = Field(default_factory=list[str], max_length=6)


class TailorOutput(_Model):
    """The structured output of one tailoring call: a headline and 2-6 sentences."""

    headline: str = Field(min_length=1, max_length=300)
    sentences: list[ProposedSentence] = Field(min_length=2, max_length=6)


def summary_text(output: TailorOutput) -> str:
    """The summary is the sentences joined: the model never writes the summary as prose."""
    return " ".join(sentence.text.strip() for sentence in output.sentences)


class EvidenceRef(_Model):
    """A profile evidence id kept by grounding, with its label for the why table."""

    id: str
    kind: EvidenceKind
    label: str


class RequirementRef(_Model):
    """A posting requirement addressed by a sentence, as the screening stored it."""

    ref: int
    requirement: str
    priority: Priority
    status: Status


class ProposalSentence(_Model):
    text: str
    requirements: list[RequirementRef]
    evidence: list[EvidenceRef]
    # Unknown ids and requirement refs the model cited: recorded, never shown as evidence.
    dropped_ids: list[str]
    dropped_refs: list[int]


class SummaryProposal(_Model):
    """The persisted output of a tailor run and the payload of its `data-summary-proposal` part."""

    source_run_id: str
    posting_index: int
    posting_name: str
    posting_score: int
    headline: str
    headline_options: list[str]
    summary: str
    word_count: int
    sentences: list[ProposalSentence]


class TailoredCv(_Model):
    """The persisted output of a Create CV run."""

    source_run_id: str
    posting_index: int
    posting_name: str
    headline: str
    summary: str
