"""Deterministic offline prospect report for `AGENT_MODEL=test` (deleted with this package)."""

import re

from app.agents.prospect.prompt import extract_field
from app.agents.prospect.schemas import (
    Gap,
    ProspectReport,
    Recommendation,
    RequirementMatch,
)
from app.profile import EvidenceIndex, Profile

_STOPWORDS = frozenset(
    {
        "and",
        "the",
        "for",
        "with",
        "our",
        "you",
        "your",
        "will",
        "this",
        "that",
        "are",
        "from",
        "have",
        "has",
        "not",
        "all",
        "any",
        "years",
        "year",
        "experience",
        "strong",
        "good",
        "great",
        "excellent",
        "ability",
        "work",
        "team",
    }
)
_CAPITALISED = re.compile(r"(?<=[a-z,;:(] )[A-Z][A-Za-z+#.]{2,}")
_MAX_MATCHES = 12  # ProspectReport.matches max_length
_MAX_EXPLANATION = 800  # RequirementMatch.explanation max_length


def _mentions(text: str, term: str) -> bool:
    """`term` occurs in `text` as a whole word ("Go" not in "good"; works for "C++", "C#")."""
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def make_test_report(profile: Profile, prompt: str) -> ProspectReport:
    """Deterministic, grounded report: skills named in the job description become matches
    (citing the profile's own evidence ids); unknown capitalised terms become gaps."""
    index = EvidenceIndex.from_profile(profile)
    jd = extract_field(prompt, "job_description")
    role = extract_field(prompt, "role_title")
    company = extract_field(prompt, "company_name")
    jd_lower = jd.lower()

    matches: list[RequirementMatch] = []
    skill_items = [(g.id, item) for g in profile.skill_groups for item in g.items]
    for group_id, item in skill_items:
        if not _mentions(jd_lower, item.lower()):
            continue
        supporting = [
            e.id
            for e in index.values()
            if e.kind != "skill_group" and _mentions((e.label + " " + e.text).lower(), item.lower())
        ][:2]
        evidence = [group_id, *supporting]
        explanation = f"The profile shows {item} in: " + "; ".join(index[i].label for i in evidence)
        matches.append(
            RequirementMatch(
                requirement=item,
                strength="strong" if len(evidence) >= 2 else "partial",
                explanation=_clip(explanation, _MAX_EXPLANATION),
                evidence_ids=evidence,
            )
        )
        if len(matches) == _MAX_MATCHES:
            break

    corpus = " ".join(
        [profile.summary, *(item for _, item in skill_items)]
        + [item.label + " " + item.text for item in index.values()]
    ).lower()
    matched = {m.requirement.lower() for m in matches}
    gaps: list[Gap] = []
    seen: set[str] = set()
    for found in _CAPITALISED.findall(jd):
        word = found.rstrip(".")
        key = word.lower()
        if key in seen or key in _STOPWORDS or key in corpus or key in matched:
            continue
        seen.add(key)
        gaps.append(
            Gap(
                requirement=word,
                explanation=f"No evidence of {word} in the candidate profile.",
                mitigation="Adjacent experience may transfer; confirm in conversation.",
            )
        )
        if len(gaps) == 5:
            break

    experience_ids: list[str] = []
    for m in matches:
        for i in m.evidence_ids:
            evidence = index[i]
            owner = evidence.parent_id if evidence.kind == "detail" else i
            if (
                owner is not None
                and owner in index
                and index[owner].kind == "experience"
                and owner not in experience_ids
            ):
                experience_ids.append(owner)
    if not experience_ids and profile.experience:
        experience_ids = [profile.experience[0].id]

    strong = sum(m.strength == "strong" for m in matches)
    if matches and strong >= 3 and not gaps:
        level = "strong_fit"
    elif len(matches) >= 2 and len(gaps) <= len(matches):
        level = "good_fit"
    elif matches:
        level = "partial_fit"
    else:
        level = "weak_fit"

    name = profile.identity.name
    return ProspectReport(
        opportunity_summary=f"{role} at {company}: {jd[:200].strip()}",
        candidate_headline=profile.identity.headline,
        matches=matches,
        gaps=gaps,
        relevant_experience_ids=experience_ids[:6],
        value_proposition=[
            f"{m.requirement}: {index[m.evidence_ids[0]].label}" for m in matches[:3]
        ]
        or [profile.identity.headline],
        introduction=f"{name} is interested in the {role} role at {company}.",
        recommendation=Recommendation(
            level=level,  # pyright: ignore[reportArgumentType]
            rationale=f"{len(matches)} requirement(s) matched, {len(gaps)} gap(s) identified.",
        ),
    )
