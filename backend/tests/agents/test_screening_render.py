import re
from datetime import date
from typing import Literal

from app.agents.screening.render import render_screening
from app.agents.screening.schemas import (
    GroundedPosting,
    GroundedRequirement,
    KeywordCoverage,
)
from app.profile import EvidenceIndex, Profile, load_profile

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
DAY = date(2026, 12, 14)

PRIORITY = Literal["must_have", "nice_to_have"]
STATUS = Literal["met", "partial", "missing"]


def requirement(
    text: str = "Python",
    priority: PRIORITY = "must_have",
    status: STATUS = "met",
    evidence_ids: tuple[str, ...] = ("exp-1",),
    unverified: bool = False,
    dropped: tuple[str, ...] = (),
) -> GroundedRequirement:
    return GroundedRequirement(
        requirement=text,
        priority=priority,
        status=status,
        original_status=status,
        evidence_ids=list(evidence_ids),
        dropped_ids=list(dropped),
        unverified=unverified,
        explanation="Used at Acme.",
    )


def posting(
    rank: int = 1,
    name: str = "Posting 1",
    score: int = 80,
    requirements: list[GroundedRequirement] | None = None,
    missing_must_haves: tuple[str, ...] = (),
    covered: tuple[str, ...] = ("Python",),
    missing_keywords: tuple[str, ...] = ("Rust",),
    percent: int | None = 50,
    must_have_met: int = 1,
    must_have_total: int = 1,
) -> GroundedPosting:
    return GroundedPosting(
        index=rank,
        name=name,
        summary="A backend role.",
        requirements=requirements or [requirement()],
        score=score,
        must_have_met=must_have_met,
        must_have_total=must_have_total,
        missing_must_haves=list(missing_must_haves),
        keywords=KeywordCoverage(
            covered=list(covered), missing=list(missing_keywords), percent=percent
        ),
        rank=rank,
    )


def render(postings: list[GroundedPosting], context: str = "") -> str:
    return render_screening(postings, PROFILE, INDEX, context, DAY)


def test_render_is_deterministic() -> None:
    assert render([posting()]) == render([posting()])


def test_html_lang_is_en() -> None:
    assert '<html lang="en">' in render([posting()])


def test_ranking_table_precedes_sections() -> None:
    html = render([posting(1, "First"), posting(2, "Second"), posting(3, "Third")])
    ranking_start = html.index('<section class="ranking"')
    first_section = html.index('<section class="posting"')
    assert ranking_start < first_section
    table = html[ranking_start:first_section]
    assert "First" in table
    assert "Second" in table
    assert "Third" in table


def test_markup_in_label_escaped() -> None:
    html = render([posting(name="<script>alert(1)</script>")])
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_no_scripts_or_event_handlers() -> None:
    html = render([posting(name="<img src=x onerror=alert(1)>")], context="<b onmouseover=x>")
    assert "<script" not in html.lower()
    assert "<img src" not in html
    assert "&lt;img" in html
    tags = re.findall(r"<[^>]+>", html)
    assert not any(re.search(r"\son[a-z]+\s*=", tag) for tag in tags)


def test_no_external_resources() -> None:
    html = render([posting()])
    assert not re.search(r"\ssrc\s*=", html.lower())
    assert all(match.startswith("data:") for match in re.findall(r"url\(([^)]*)\)", html))


def _profile_with_detail() -> Profile:
    return Profile.model_validate(
        {
            "metadata": {"synthetic": True, "version": 2},
            "language": "en",
            "identity": {"name": "Alex Example", "headline": "Backend Engineer"},
            "summary": "Backend engineer.",
            "headline_options": ["Backend Engineer"],
            "experience": [
                {
                    "id": "exp-1",
                    "org": "Acme",
                    "role": "Engineer",
                    "start": "2020-01",
                    "description": "Built services.",
                    "details": [{"id": "exp-1.d1", "text": "Wrote Rust services."}],
                }
            ],
            "education": [],
            "languages": [],
            "skill_groups": [{"id": "skill-backend", "label": "Backend", "items": ["Python"]}],
            "projects": [],
            "practices": {"title": "Workflow", "items": ["Small PRs"]},
        }
    )


def test_detail_evidence_shows_text_and_parent() -> None:
    profile = _profile_with_detail()
    index = EvidenceIndex.from_profile(profile)
    html = render_screening(
        [posting(requirements=[requirement(evidence_ids=("exp-1.d1",))])],
        profile,
        index,
        "",
        DAY,
    )
    assert "Wrote Rust services." in html
    assert "Engineer at Acme" in html
    assert "exp-1.d1" not in html


def test_flagged_row_shows_unverified_and_dropped_ids() -> None:
    flagged = requirement(
        status="missing", evidence_ids=(), unverified=True, dropped=("exp-999",)
    )
    html = render([posting(requirements=[flagged])])
    assert "Unverified" in html
    assert "exp-999" in html
    assert "Missing" in html


def test_missing_must_haves_callout_only_when_present() -> None:
    html = render(
        [
            posting(1, "With gaps", missing_must_haves=("SQL",)),
            posting(2, "Complete", missing_must_haves=()),
        ]
    )
    assert html.count('class="callout missing-must-haves"') == 1
    assert "SQL" in html


def test_synthetic_note() -> None:
    assert "fictional" in render([posting()]).lower()


def test_print_rules_present() -> None:
    html = render([posting()])
    assert "@page" in html
    assert "break-before: page" in html
    assert "print-color-adjust" in html


def test_method_note_present() -> None:
    html = render([posting()])
    assert "computed by code" in html
    assert "must-have" in html.lower()
