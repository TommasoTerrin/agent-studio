"""Deterministic keyword extraction and coverage for a pasted posting."""

import re
from dataclasses import dataclass

from app.agents.screening.schemas import KeywordCoverage
from app.agents.screening.text import STOPWORDS, mentions, profile_corpus
from app.profile import Profile

_CAPITALISED = re.compile(r"(?<=[a-z0-9,;:(/] )[A-Z][A-Za-z0-9+#.\-]{1,}")
_ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]{1,5}\b")
_MAX_KEYWORDS = 40


@dataclass(frozen=True, slots=True)
class Keyword:
    display: str
    key: str


def _usable(term: str) -> Keyword | None:
    stripped = term.strip().rstrip(".,-").strip()
    key = stripped.lower()
    if len(key) < 2 or key in STOPWORDS:
        return None
    return Keyword(display=stripped, key=key)


def extract_keywords(posting_text: str, profile: Profile) -> list[Keyword]:
    """Profile skills named in the posting, then capitalised terms, then acronyms."""
    found: list[Keyword] = []
    seen: set[str] = set()

    def add(keyword: Keyword | None) -> None:
        if keyword is not None and keyword.key not in seen:
            seen.add(keyword.key)
            found.append(keyword)

    for group in profile.skill_groups:
        for item in group.items:
            if mentions(posting_text, item):
                add(_usable(item))
    for match in _CAPITALISED.finditer(posting_text):
        add(_usable(match.group(0)))
    for match in _ACRONYM.finditer(posting_text):
        add(_usable(match.group(0)))
    return found[:_MAX_KEYWORDS]


def keyword_coverage(posting_text: str, profile: Profile) -> KeywordCoverage:
    """Which extracted keywords the profile corpus mentions, with a rounded percentage."""
    keywords = extract_keywords(posting_text, profile)
    corpus = profile_corpus(profile)
    covered: list[str] = []
    missing: list[str] = []
    for keyword in keywords:
        target = covered if mentions(corpus, keyword.key) else missing
        target.append(keyword.display)
    total = len(keywords)
    percent = None if total == 0 else (200 * len(covered) + total) // (2 * total)
    return KeywordCoverage(covered=covered, missing=missing, percent=percent)
