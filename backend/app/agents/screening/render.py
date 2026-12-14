"""Deterministic HTML rendering of a grounded screening result. The model never emits HTML."""

from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.agents.screening.schemas import GroundedPosting
from app.profile import EvidenceIndex, Profile

_SAFE_LINK_SCHEMES = frozenset({"http", "https"})
_KIND_LABELS = {
    "experience": "Experience",
    "project": "Project",
    "skill_group": "Skills",
    "detail": "Detail",
}
_STATUS_LABELS = {"met": "Met", "partial": "Partial", "missing": "Missing"}
_PRIORITY_LABELS = {"must_have": "Must-have", "nice_to_have": "Nice-to-have"}
_DIR = Path(__file__).parent / "templates"
_ENV = Environment(
    loader=FileSystemLoader(_DIR),
    autoescape=select_autoescape(["html", "j2"]),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)
_CSS = (_DIR / "screening.css").read_text(encoding="utf-8")


def _evidence(index: EvidenceIndex, evidence_id: str) -> dict[str, str]:
    item = index.get(evidence_id)
    if item is None:  # grounding drops unknown ids, so this is only defence in depth
        return {"kind": "Unknown", "label": evidence_id}
    return {"kind": _KIND_LABELS[item.kind], "label": item.label}


def _posting(index: EvidenceIndex, posting: GroundedPosting) -> dict[str, object]:
    return {
        "rank": posting.rank,
        "name": posting.name,
        "score": posting.score,
        "must_have_met": posting.must_have_met,
        "must_have_total": posting.must_have_total,
        "missing_must_haves": posting.missing_must_haves,
        "summary": posting.summary,
        "keywords": {
            "percent": posting.keywords.percent,
            "covered": posting.keywords.covered,
            "missing": posting.keywords.missing,
        },
        "requirements": [
            {
                "requirement": requirement.requirement,
                "priority": _PRIORITY_LABELS[requirement.priority],
                "status": _STATUS_LABELS[requirement.status],
                "explanation": requirement.explanation,
                "evidence": [_evidence(index, i) for i in requirement.evidence_ids],
                "unverified": requirement.unverified,
                "dropped_ids": requirement.dropped_ids,
            }
            for requirement in posting.requirements
        ],
    }


def render_screening(
    postings: list[GroundedPosting],
    profile: Profile,
    index: EvidenceIndex,
    context: str,
    generated_on: date,
) -> str:
    """Same inputs always produce byte-identical HTML (the date is an explicit input)."""
    ranked = [_posting(index, posting) for posting in postings]
    links = [
        {
            "label": link.label,
            "url": link.url,
            # Link already validates the scheme; checked again here as defence in depth.
            "safe": urlparse(link.url).scheme.lower() in _SAFE_LINK_SCHEMES,
        }
        for link in profile.public_links()
    ]
    return _ENV.get_template("screening.html.j2").render(
        css=_CSS,
        candidate=profile.identity,
        synthetic=profile.metadata.synthetic,
        context=context,
        postings=ranked,
        count=len(ranked),
        links=links,
        generated_on=generated_on.isoformat(),
    )
