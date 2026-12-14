"""Text helpers shared by the screening agent: word matching, stopwords, profile corpus."""

import re

from app.profile import Profile

STOPWORDS = frozenset(
    {
        # English
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "company",
        "do",
        "for",
        "from",
        "has",
        "have",
        "he",
        "her",
        "his",
        "in",
        "is",
        "it",
        "its",
        "job",
        "more",
        "must",
        "not",
        "of",
        "on",
        "or",
        "our",
        "role",
        "she",
        "should",
        "so",
        "team",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "which",
        "who",
        "will",
        "with",
        "work",
        "would",
        "year",
        "years",
        "you",
        "your",
        "experience",
        # Italian
        "che",
        "chi",
        "con",
        "cui",
        "da",
        "dal",
        "dei",
        "del",
        "della",
        "delle",
        "di",
        "e",
        "gli",
        "ha",
        "hanno",
        "i",
        "il",
        "la",
        "le",
        "lo",
        "ma",
        "nel",
        "nella",
        "non",
        "o",
        "per",
        "più",
        "può",
        "sarà",
        "se",
        "sei",
        "si",
        "sia",
        "sono",
        "su",
        "sul",
        "tra",
        "un",
        "una",
        "uno",
        "vi",
        "voi",
        # Months, weekdays and generic time words
        "gennaio",
        "febbraio",
        "marzo",
        "aprile",
        "maggio",
        "giugno",
        "luglio",
        "agosto",
        "settembre",
        "ottobre",
        "novembre",
        "dicembre",
        "lunedì",
        "martedì",
        "mercoledì",
        "giovedì",
        "venerdì",
        "sabato",
        "domenica",
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "month",
        "months",
        "day",
        "days",
        "week",
        "weeks",
    }
)


def mentions(text: str, term: str) -> bool:
    """Whether ``term`` occurs in ``text`` as a whole word, case-insensitively."""
    pattern = rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])"
    return re.search(pattern, text.lower()) is not None


def profile_corpus(profile: Profile) -> str:
    """Every human-written text of the profile, in one string, for keyword coverage."""
    parts: list[str] = [profile.summary, *profile.headline_options]
    for experience in profile.experience:
        parts += [experience.role, experience.org, experience.description]
        parts += [detail.text for detail in experience.details]
    for project in profile.projects:
        parts += [project.name, project.description]
        if project.url:
            parts.append(project.url)
        parts += [detail.text for detail in project.details]
    for group in profile.skill_groups:
        parts += [group.label, *group.items]
        if group.note:
            parts.append(group.note)
        parts += [detail.text for detail in group.details]
    for education in profile.education:
        parts += [education.institution, education.degree]
        if education.badge:
            parts.append(education.badge)
    for language in profile.languages:
        parts.append(language.name)
    if profile.practices is not None:
        parts += [profile.practices.title, *profile.practices.items]
    return "\n".join(parts)
