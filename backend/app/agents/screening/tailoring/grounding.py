"""Pure code-side rules of a tailoring proposal: length, headline and evidence grounding.

There is no keyword filter: the model may relate the profile to adjacent skills the posting asks
for (phrased honestly); the user reviews every proposal and its cited evidence before Create CV.
"""

from dataclasses import dataclass, field

from app.agents.screening.schemas import GroundedPosting
from app.agents.screening.tailoring.schemas import (
    EvidenceRef,
    ProposalSentence,
    ProposedSentence,
    RequirementRef,
    SummaryProposal,
    TailorOutput,
    summary_text,
)
from app.profile import EvidenceIndex
from app.profile.schema import check_summary

MIN_SUMMARY_WORDS = 60


@dataclass(frozen=True, slots=True)
class Problems:
    """What `check_proposal` found. Hard problems fail the last attempt; soft ones get dropped."""

    hard: list[str] = field(default_factory=list[str])
    soft: list[str] = field(default_factory=list[str])
    words: int = 0
    chars: int = 0

    def any(self) -> bool:
        return bool(self.hard or self.soft)

    def message(self) -> str:
        """One retry message listing the measured counts and every offending id and ref."""
        measured = f"The summary has {self.words} words and {self.chars} characters."
        return " ".join([measured, *self.hard, *self.soft])


def _sentence_label(position: int) -> str:
    return f"Sentence {position}"


def check_proposal(
    output: TailorOutput,
    index: EvidenceIndex,
    requirement_count: int,
    headline_options: list[str],
) -> Problems:
    """Check a model proposal against the code rules: evidence, length and approved headline."""
    hard: list[str] = []
    soft: list[str] = []

    if output.headline not in headline_options:
        hard.append(
            f"The headline {output.headline!r} is not one of the approved headline options."
        )
    summary = summary_text(output)
    words = len(summary.split())
    if words < MIN_SUMMARY_WORDS:
        hard.append(f"The summary has {words} words; at least {MIN_SUMMARY_WORDS} are required.")
    try:
        check_summary(summary)
    except ValueError as exc:
        hard.append(f"The summary {exc}.")

    for position, sentence in enumerate(output.sentences, start=1):
        unknown_ids = [i for i in sentence.evidence_ids if i not in index]
        if len(unknown_ids) == len(sentence.evidence_ids):
            cited = ", ".join(unknown_ids) or "none"
            hard.append(f"{_sentence_label(position)} cites no valid evidence id (cited: {cited}).")
        elif unknown_ids:
            soft.append(
                f"{_sentence_label(position)} cites unknown evidence ids: "
                + ", ".join(unknown_ids)
                + "."
            )
        bad_refs = [r for r in sentence.requirement_refs if r < 1 or r > requirement_count]
        if bad_refs:
            soft.append(
                f"{_sentence_label(position)} cites unknown requirement numbers: "
                + ", ".join(f"R{r}" for r in bad_refs)
                + f" (the posting has {requirement_count})."
            )

    return Problems(hard=hard, soft=soft, words=words, chars=len(summary))


def _ground_sentence(
    position: int, sentence: ProposedSentence, index: EvidenceIndex, posting: GroundedPosting
) -> ProposalSentence:
    kept_ids: list[str] = []
    dropped_ids: list[str] = []
    for evidence_id in sentence.evidence_ids:
        if evidence_id not in index:
            if evidence_id not in dropped_ids:
                dropped_ids.append(evidence_id)
        elif evidence_id not in kept_ids:
            kept_ids.append(evidence_id)

    kept_refs: list[int] = []
    dropped_refs: list[int] = []
    for ref in sentence.requirement_refs:
        if 1 <= ref <= len(posting.requirements):
            if ref not in kept_refs:
                kept_refs.append(ref)
        elif ref not in dropped_refs:
            dropped_refs.append(ref)

    evidence = [EvidenceRef(id=i, kind=index[i].kind, label=index[i].label) for i in kept_ids]
    requirements = [
        RequirementRef(
            ref=ref,
            requirement=posting.requirements[ref - 1].requirement,
            priority=posting.requirements[ref - 1].priority,
            status=posting.requirements[ref - 1].status,
        )
        for ref in kept_refs
    ]
    return ProposalSentence(
        text=sentence.text.strip(),
        requirements=requirements,
        evidence=evidence,
        dropped_ids=dropped_ids,
        dropped_refs=dropped_refs,
    )


def ground_proposal(
    output: TailorOutput,
    index: EvidenceIndex,
    *,
    source_run_id: str,
    posting_index: int,
    posting: GroundedPosting,
    headline_options: list[str],
) -> SummaryProposal:
    """Build the grounded proposal: unknown ids and refs dropped, labels resolved from the index."""
    summary = summary_text(output)
    return SummaryProposal(
        source_run_id=source_run_id,
        posting_index=posting_index,
        posting_name=posting.name,
        posting_score=posting.score,
        headline=output.headline,
        headline_options=list(headline_options),
        summary=summary,
        word_count=len(summary.split()),
        sentences=[
            _ground_sentence(position, sentence, index, posting)
            for position, sentence in enumerate(output.sentences, start=1)
        ],
    )
