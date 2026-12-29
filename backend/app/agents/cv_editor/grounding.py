"""Pure code-side rules of a rewrite proposal: length, evidence ids and numbers.

No keyword filter: the reviewer reads every sentence next to the evidence ids it cites. The rules
here are only what code can decide with certainty: the text is not blank, it fits the field's
limit, every sentence cites an id of the target item, and every number it states appears in the
item's own facts (or in the profile, for the summary).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.agents.cv_editor.schemas import (
    EvidenceRef,
    ProposedSentence,
    RewriteOutput,
    RewriteProposal,
    Target,
    WhyRow,
    rewrite_text,
)
from app.profile import EvidenceIndex

NUMBER = re.compile(r"\d+(?:[.,]\d+)?%?")


@dataclass(frozen=True, slots=True)
class Limits:
    """The field's own limit: characters always, words for the summary."""

    max_chars: int
    max_words: int | None = None


@dataclass(frozen=True, slots=True)
class Problems:
    """What `check_rewrite` found. Hard problems fail the last attempt; soft ones get dropped."""

    hard: list[str] = field(default_factory=list[str])
    soft: list[str] = field(default_factory=list[str])
    words: int = 0
    chars: int = 0

    def any(self) -> bool:
        return bool(self.hard or self.soft)

    def message(self) -> str:
        """One retry message listing the measured counts, every offending id and every number."""
        measured = f"The text has {self.words} words and {self.chars} characters."
        return " ".join([measured, *self.hard, *self.soft])


def _digits(token: str) -> str:
    return token.rstrip("%")


def _source_numbers(source_text: str) -> set[str]:
    return {_digits(token) for token in NUMBER.findall(source_text)}


def _offending_numbers(text: str, source_text: str) -> list[str]:
    source = _source_numbers(source_text)
    offending: list[str] = []
    for token in NUMBER.findall(text):
        if _digits(token) not in source and token not in offending:
            offending.append(token)
    return offending


def check_rewrite(
    output: RewriteOutput,
    allowed_ids: Sequence[str],
    limits: Limits,
    source_text: str,
) -> Problems:
    """Check one model proposal against the code rules of its target item."""
    allowed = set(allowed_ids)
    text = rewrite_text(output)
    words = len(text.split())
    hard: list[str] = []
    soft: list[str] = []

    if not text.strip():
        hard.append("The text is blank.")
    if len(text) > limits.max_chars:
        hard.append(f"The text has {len(text)} characters; the limit is {limits.max_chars}.")
    if limits.max_words is not None and words > limits.max_words:
        hard.append(f"The text has {words} words; the limit is {limits.max_words}.")
    offending = _offending_numbers(text, source_text)
    if offending:
        hard.append(
            "The text states numbers that are not in its source: " + ", ".join(offending) + "."
        )

    for position, sentence in enumerate(output.sentences, start=1):
        foreign = list(dict.fromkeys(i for i in sentence.evidence_ids if i not in allowed))
        own = [i for i in sentence.evidence_ids if i in allowed]
        if not own:
            cited = ", ".join(foreign) or "none"
            hard.append(f"Sentence {position} cites no evidence id of this item (cited: {cited}).")
        elif foreign:
            soft.append(
                f"Sentence {position} cites ids that are not this item's evidence: "
                + ", ".join(foreign)
                + "."
            )

    return Problems(hard=hard, soft=soft, words=words, chars=len(text))


def _why_row(sentence: ProposedSentence, index: EvidenceIndex, allowed: set[str]) -> WhyRow:
    kept: list[str] = []
    dropped: list[str] = []
    for evidence_id in sentence.evidence_ids:
        if evidence_id in allowed and evidence_id in index:
            if evidence_id not in kept:
                kept.append(evidence_id)
        elif evidence_id not in dropped:
            dropped.append(evidence_id)
    evidence = [EvidenceRef(id=i, kind=index[i].kind, label=index[i].label) for i in kept]
    return WhyRow(sentence=sentence.text.strip(), evidence=evidence, dropped_ids=dropped)


def ground_rewrite(
    output: RewriteOutput,
    index: EvidenceIndex,
    *,
    target: Target,
    base_version: str,
    before: str,
    allowed_ids: Sequence[str],
) -> RewriteProposal:
    """Build the persisted proposal: kept ids with labels, unknown or foreign ids dropped."""
    allowed = set(allowed_ids)
    text = rewrite_text(output)
    return RewriteProposal(
        target=target,
        base_version=base_version,
        before=before,
        text=text,
        why=[_why_row(sentence, index, allowed) for sentence in output.sentences],
        words=len(text.split()),
        chars=len(text),
    )
