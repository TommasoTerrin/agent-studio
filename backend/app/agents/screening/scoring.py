"""Code-side display names, grounding, score, counts and ranking of grounded postings."""

from app.agents.screening.inputs import Posting
from app.agents.screening.keywords import keyword_coverage
from app.agents.screening.schemas import GroundedPosting, GroundedRequirement, PostingAnalysis
from app.profile import EvidenceIndex, Profile

_PRIORITY_WEIGHT: dict[str, int] = {"must_have": 3, "nice_to_have": 1}
_STATUS_HALVES: dict[str, int] = {"met": 2, "partial": 1, "missing": 0}


def display_name(index: int, posting: Posting, analysis: PostingAnalysis) -> str:
    """The posting's label, else "role at company", else the role, else "Posting N"."""
    label = posting.label.strip()
    if label:
        return label
    role = (analysis.role_title or "").strip()
    company = (analysis.company or "").strip()
    if role and company:
        return f"{role} at {company}"
    if role:
        return role
    return f"Posting {index}"


def score(requirements: list[GroundedRequirement]) -> int:
    """Must-have 3, nice-to-have 1, met 2 / partial 1 / missing 0 halves; round half up."""
    numerator = sum(
        _PRIORITY_WEIGHT[requirement.priority] * _STATUS_HALVES[requirement.status]
        for requirement in requirements
    )
    denominator = 2 * sum(_PRIORITY_WEIGHT[requirement.priority] for requirement in requirements)
    if denominator == 0:
        return 0
    return (200 * numerator + denominator) // (2 * denominator)


def counts(requirements: list[GroundedRequirement]) -> tuple[int, int, list[str]]:
    """Met must-haves, total must-haves and the texts of the missing must-haves."""
    must_haves = [r for r in requirements if r.priority == "must_have"]
    met = sum(1 for requirement in must_haves if requirement.status == "met")
    missing = [r.requirement for r in must_haves if r.status == "missing"]
    return met, len(must_haves), missing


def ground_posting(
    index: int,
    posting: Posting,
    analysis: PostingAnalysis,
    evidence_index: EvidenceIndex,
    profile: Profile,
) -> GroundedPosting:
    """Keep known evidence ids, flag unevidenced claims as missing, then score and rank."""
    requirements: list[GroundedRequirement] = []
    for assessment in analysis.requirements:
        known: list[str] = []
        dropped: list[str] = []
        for evidence_id in assessment.evidence_ids:
            if evidence_id in evidence_index:
                if evidence_id not in known:
                    known.append(evidence_id)
            elif evidence_id not in dropped:
                dropped.append(evidence_id)
        status = assessment.status
        unverified = False
        if status in ("met", "partial") and not known:
            status = "missing"
            unverified = True
        requirements.append(
            GroundedRequirement(
                requirement=assessment.requirement,
                priority=assessment.priority,
                status=status,
                original_status=assessment.status,
                evidence_ids=known,
                dropped_ids=dropped,
                unverified=unverified,
                explanation=assessment.explanation,
            )
        )
    must_have_met, must_have_total, missing_must_haves = counts(requirements)
    return GroundedPosting(
        index=index,
        name=display_name(index, posting, analysis),
        role_title=analysis.role_title,
        company=analysis.company,
        summary=analysis.summary,
        requirements=requirements,
        score=score(requirements),
        must_have_met=must_have_met,
        must_have_total=must_have_total,
        missing_must_haves=missing_must_haves,
        keywords=keyword_coverage(posting.text, profile),
    )


def rank(postings: list[GroundedPosting]) -> list[GroundedPosting]:
    """Score desc, fewer missing must-haves, then input order; ranks 1..n."""
    ordered = sorted(
        postings,
        key=lambda posting: (-posting.score, len(posting.missing_must_haves), posting.index),
    )
    return [
        posting.model_copy(update={"rank": position})
        for position, posting in enumerate(ordered, start=1)
    ]
