"""Deterministic offline tailored summary for `AGENT_MODEL=test`, built only from profile text."""

import re

from app.agents.screening.prompt import extract_tag
from app.agents.screening.tailoring.grounding import MIN_SUMMARY_WORDS
from app.agents.screening.tailoring.schemas import ProposedSentence, TailorOutput
from app.profile import EvidenceIndex, Profile
from app.profile.evidence import EvidenceItem
from app.profile.schema import MAX_SUMMARY_CHARS, MAX_SUMMARY_WORDS

MAX_SENTENCES = 6
MAX_SENTENCE_WORDS = 45
MAX_SENTENCE_CHARS = 400
MAX_REFS = 6

_REQUIREMENT_LINE = re.compile(r"^R(\d+) \| ([^|]+) \| ([^|]+) \| (.+) \| evidence: (.*)$")
_WORD = re.compile(r"[a-z0-9]+")


def _parse_requirements(block: str) -> list[tuple[int, str, list[str]]]:
    """Parse `R{n} | priority | status | requirement | evidence: ids` lines into parts."""
    parsed: list[tuple[int, str, list[str]]] = []
    for line in block.splitlines():
        match = _REQUIREMENT_LINE.match(line.strip())
        if match is None:
            continue
        evidence = match.group(5).strip()
        ids = (
            []
            if evidence in {"", "none"}
            else [item.strip() for item in evidence.split(",") if item.strip()]
        )
        parsed.append((int(match.group(1)), match.group(3).strip(), ids))
    return parsed


def _candidate_ids(
    lines: list[tuple[int, str, list[str]]], index: EvidenceIndex
) -> tuple[list[str], dict[str, list[int]]]:
    """Met/partial evidence first, then every experience and project, then anything left."""
    refs: dict[str, list[int]] = {}
    candidates: list[str] = []
    for number, status, ids in lines:
        for evidence_id in ids:
            if evidence_id not in index:
                continue
            known = refs.setdefault(evidence_id, [])
            if number not in known and len(known) < MAX_REFS:
                known.append(number)
            if status in {"met", "partial"} and evidence_id not in candidates:
                candidates.append(evidence_id)
    for item in index.values():
        if item.kind in {"experience", "project"} and item.id not in candidates:
            candidates.append(item.id)
    for item in index.values():
        if item.id not in candidates:
            candidates.append(item.id)
    return candidates, refs


def _first_sentence(item: EvidenceItem, index: EvidenceIndex) -> str:
    """First sentence of the item's CV-facing text; a detail id uses its parent's text."""
    if item.kind == "detail" and item.parent_id is not None:
        item = index[item.parent_id]
    text = " ".join(item.text.split())
    first = text.split(". ", 1)[0].strip().rstrip(".")
    if not first:
        first = item.label
    return first + "."


def _clip(sentence: str, max_words: int, max_chars: int) -> str | None:
    """Clip at a word boundary to fit the limits and end with a period."""
    if max_words < 1 or max_chars < 2:
        return None
    kept: list[str] = []
    for word in sentence.split():
        if len(kept) == max_words:
            break
        candidate = " ".join([*kept, word])
        if len(candidate) + 1 > max_chars:
            break
        kept.append(word)
    if not kept:
        return None
    return " ".join(kept).rstrip(",;:.") + "."


def _headline(profile: Profile, posting_text: str) -> str:
    """The option sharing the most lowercase words with the posting text (ties: profile order)."""
    posting_words = set(_WORD.findall(posting_text.lower()))

    def score(option: str) -> int:
        return len(set(_WORD.findall(option.lower())) & posting_words)

    return max(profile.headline_options, key=score)


def make_test_proposal(profile: Profile, index: EvidenceIndex, prompt: str) -> TailorOutput:
    """Build a deterministic draft summary from the profile, inside the summary limits."""
    posting_text = extract_tag(prompt, "job_posting")
    lines = _parse_requirements(extract_tag(prompt, "screening_requirements"))
    candidates, refs = _candidate_ids(lines, index)

    sentences: list[ProposedSentence] = []
    words = 0
    chars = 0
    for evidence_id in candidates:
        if len(sentences) == MAX_SENTENCES:
            break
        if words >= MIN_SUMMARY_WORDS and len(sentences) >= 2:
            break
        room_words = min(MAX_SENTENCE_WORDS, MAX_SUMMARY_WORDS - words)
        room_chars = min(MAX_SENTENCE_CHARS, MAX_SUMMARY_CHARS - chars - (1 if sentences else 0))
        text = _clip(_first_sentence(index[evidence_id], index), room_words, room_chars)
        if text is None:
            continue
        sentences.append(
            ProposedSentence(
                text=text,
                requirement_refs=refs.get(evidence_id, []),
                evidence_ids=[evidence_id],
            )
        )
        words += len(text.split())
        chars += len(text) + (1 if len(sentences) > 1 else 0)

    return TailorOutput(headline=_headline(profile, posting_text), sentences=sentences)
