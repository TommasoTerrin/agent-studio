"""Deterministic HTML rendering of a validated report. The model never emits HTML."""

import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.agents.prospect.schemas import ProspectBrief, ProspectReport
from app.profile import EvidenceIndex, Profile

_SAFE_LINK_SCHEMES = frozenset({"http", "https"})
_KIND_LABELS = {
    "experience": "Experience",
    "project": "Project",
    "skill_group": "Skills",
    "detail": "Detail",
}
_DIR = Path(__file__).parent / "templates"
_ENV = Environment(
    loader=FileSystemLoader(_DIR),
    autoescape=select_autoescape(["html", "j2"]),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)
_CSS = (_DIR / "prospect.css").read_text(encoding="utf-8")
_RECOMMENDATION_LABELS = {
    "strong_fit": "Strong fit",
    "good_fit": "Good fit",
    "partial_fit": "Partial fit",
    "weak_fit": "Weak fit",
}


_LANG_CODE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")


def _html_lang(language: str) -> str:
    """The report language when it is a short BCP 47 code, otherwise `en`."""
    return language if _LANG_CODE.fullmatch(language) else "en"


def render_report(
    report: ProspectReport,
    brief: ProspectBrief,
    profile: Profile,
    index: EvidenceIndex,
    generated_on: date,
) -> str:
    """Same inputs always produce byte-identical HTML (the date is an explicit input)."""
    matches = [
        {
            "requirement": m.requirement,
            "strength": m.strength,
            "explanation": m.explanation,
            "evidence": [
                {"kind": _KIND_LABELS[index[i].kind], "label": index[i].label}
                for i in m.evidence_ids
                if i in index
            ],
        }
        for m in report.matches
    ]
    experiences_by_id = {e.id: e for e in profile.experience}
    experiences = [
        {
            "role": e.role,
            "company": e.org,
            "period": f"{e.start} to {e.end or 'present'}",
            "summary": e.description,
        }
        for i in report.relevant_experience_ids
        if (e := experiences_by_id.get(i)) is not None
    ]
    links = [
        {
            "label": link.label,
            "url": link.url,
            # Link already validates the scheme; checked again here as defence in depth.
            "safe": urlparse(link.url).scheme.lower() in _SAFE_LINK_SCHEMES,
        }
        for link in profile.public_links()
    ]
    return _ENV.get_template("prospect.html.j2").render(
        lang=_html_lang(report.language),
        css=_CSS,
        candidate=profile.identity,
        summary=profile.summary,
        synthetic=profile.metadata.synthetic,
        company_name=brief.company_name,
        role_title=brief.role_title,
        report=report,
        matches=matches,
        experiences=experiences,
        links=links,
        recommendation_label=_RECOMMENDATION_LABELS[report.recommendation.level],
        generated_on=generated_on.isoformat(),
    )
