"""Input, model output and persisted proposal of the cv-editor agent (design decision 8)."""

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from app.profile.evidence import EvidenceKind

INSTRUCTION_MAX = 300
TARGET_ID_MAX = 100
SENTENCE_MAX = 900


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SummaryTarget(_Strict):
    type: Literal["summary"] = "summary"


class ExperienceTarget(_Strict):
    type: Literal["experience"] = "experience"
    id: str = Field(min_length=1, max_length=TARGET_ID_MAX)


class ProjectTarget(_Strict):
    type: Literal["project"] = "project"
    id: str = Field(min_length=1, max_length=TARGET_ID_MAX)


Target = Annotated[
    Union[  # noqa: UP007 - a runtime union of the three target models
        SummaryTarget, ExperienceTarget, ProjectTarget
    ],
    Field(discriminator="type"),
]


class RewriteInput(_Strict):
    """`{kind: "rewrite", target, instruction?, base_version}`."""

    kind: Literal["rewrite"] = "rewrite"
    target: Target
    instruction: str | None = Field(default=None, max_length=INSTRUCTION_MAX)
    base_version: str = Field(min_length=12, max_length=12, pattern=r"^[0-9a-f]{12}$")


class ProposedSentence(_Model):
    """One sentence as the model proposes it: code joins them into the text."""

    text: str = Field(min_length=1, max_length=SENTENCE_MAX)
    evidence_ids: list[str] = Field(default_factory=list[str], max_length=8)


class RewriteOutput(_Model):
    """The structured output of one rewrite call."""

    sentences: list[ProposedSentence] = Field(min_length=1, max_length=12)


def rewrite_text(output: RewriteOutput) -> str:
    """The proposed text is the sentences joined; the model never writes prose around them."""
    return " ".join(sentence.text.strip() for sentence in output.sentences)


class EvidenceRef(_Model):
    """A profile evidence id kept by grounding, with its label for the why table."""

    id: str
    kind: EvidenceKind
    label: str


class WhyRow(_Model):
    """One sentence of the proposal and what it cites: the why table of the card."""

    sentence: str
    evidence: list[EvidenceRef]
    # Ids the model cited that are unknown or not the target's own: never shown as evidence.
    dropped_ids: list[str]


class RewriteProposal(_Model):
    """The persisted output of a cv-editor run; shown as a card, never written to the profile."""

    target: Target
    base_version: str
    before: str
    text: str
    why: list[WhyRow]
    words: int
    chars: int
