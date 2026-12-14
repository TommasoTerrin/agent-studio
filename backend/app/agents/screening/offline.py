"""Deterministic offline screening analysis for `AGENT_MODEL=test`."""

import re

from app.agents.screening.keywords import extract_keywords
from app.agents.screening.prompt import extract_tag
from app.agents.screening.schemas import PostingAnalysis, RequirementAssessment
from app.agents.screening.text import mentions, profile_corpus
from app.profile import EvidenceIndex, Profile

_MAX_REQUIREMENTS = 25
_MAX_MISSING_KEYWORDS = 5
_MAX_EXPLANATION = 600
_MUST_MARKERS = ("must", "required", "essential", "minimum")


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _sentences(text: str) -> list[str]:
    return [sentence for sentence in re.split(r"[.;\n]", text) if sentence.strip()]


def _is_required(item: str, text: str) -> bool:
    return any(
        mentions(sentence, item) and any(marker in sentence.lower() for marker in _MUST_MARKERS)
        for sentence in _sentences(text)
    )


def make_test_analysis(profile: Profile, prompt: str) -> PostingAnalysis:
    """Skills named in the posting become requirements; uncovered keywords become missing ones."""
    text = extract_tag(prompt, "job_posting")
    index = EvidenceIndex.from_profile(profile)
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    summary = " ".join(text.split())[:200].strip() or "Job posting."

    requirements: list[RequirementAssessment] = []
    for group in profile.skill_groups:
        for item in group.items:
            if not mentions(text, item):
                continue
            supporting = [
                evidence.id
                for evidence in index.values()
                if evidence.kind != "skill_group"
                and mentions((evidence.label + " " + evidence.text).lower(), item)
            ][:2]
            evidence_ids = [group.id, *supporting]
            requirements.append(
                RequirementAssessment(
                    requirement=_clip(item, 300),
                    priority="must_have" if _is_required(item, text) else "nice_to_have",
                    status="met" if len(evidence_ids) >= 2 else "partial",
                    evidence_ids=evidence_ids,
                    explanation=_clip(
                        f"The profile shows {item} in: "
                        + "; ".join(index[i].label for i in evidence_ids),
                        600,
                    ),
                )
            )
            if len(requirements) == _MAX_REQUIREMENTS:
                return PostingAnalysis(
                    role_title=_clip(first_line, 200) or None,
                    summary=summary,
                    requirements=requirements,
                )

    corpus = profile_corpus(profile).lower()
    missing = 0
    for keyword in extract_keywords(text, profile):
        if missing == _MAX_MISSING_KEYWORDS or len(requirements) == _MAX_REQUIREMENTS:
            break
        if mentions(corpus, keyword.key):
            continue
        requirements.append(
            RequirementAssessment(
                requirement=_clip(keyword.display, 300),
                priority="must_have",
                status="missing",
                evidence_ids=[],
                explanation=_clip(
                    f"No evidence of {keyword.display} in the candidate profile.", _MAX_EXPLANATION
                ),
            )
        )
        missing += 1

    if not requirements:
        requirements.append(
            RequirementAssessment(
                requirement="General fit",
                priority="nice_to_have",
                status="missing",
                evidence_ids=[],
                explanation="No requirement could be matched against the candidate profile.",
            )
        )

    return PostingAnalysis(
        role_title=_clip(first_line, 200) or None,
        summary=summary,
        requirements=requirements,
    )
