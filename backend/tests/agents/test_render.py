import re
from datetime import date

import pytest

from app.agents.prospect.render import render_report
from app.agents.prospect.schemas import ProspectBrief, ProspectReport
from app.profile import EvidenceIndex, Profile, load_profile
from app.profile.schema import Link

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
DAY = date(2026, 1, 15)
BRIEF = ProspectBrief(
    company_name="Acme",
    role_title="Backend Engineer",
    job_description="We need a backend engineer with Python and PostgreSQL experience.",
)


def make_report(**over: object) -> ProspectReport:
    data: dict[str, object] = {
        "opportunity_summary": "A backend platform role.",
        "candidate_headline": "Backend and AI engineer",
        "matches": [
            {
                "requirement": "Python",
                "strength": "strong",
                "explanation": "Deep Python experience.",
                "evidence_ids": ["exp-2.d1", "exp-2"],
            }
        ],
        "gaps": [{"requirement": "Rust", "explanation": "None.", "mitigation": "Learns fast."}],
        "relevant_experience_ids": ["exp-2"],
        "value_proposition": ["Reliable services"],
        "introduction": "Hello Acme.",
        "recommendation": {"level": "good_fit", "rationale": "Mostly aligned."},
    }
    return ProspectReport.model_validate(data | over)


def render(report: ProspectReport | None = None, brief: ProspectBrief = BRIEF) -> str:
    return render_report(report or make_report(), brief, PROFILE, INDEX, DAY)


def test_rendering_is_deterministic() -> None:
    assert render() == render()


def test_sections_appear_in_order() -> None:
    html = render()
    headings = re.findall(r"<h2>(.*?)</h2>", html)
    assert headings == [
        "Candidate summary",
        "Opportunity context",
        "Requirement matching",
        "Relevant experience",
        "Gaps and limitations",
        "Value proposition",
        "Professional introduction",
        "Recommendation",
    ]
    assert html.index("<header") < html.index("Candidate summary") < html.index("<footer")


def test_evidence_is_shown_by_label_not_only_id() -> None:
    html = render()
    label = INDEX["exp-2.d1"].label
    assert (
        label
        == "Senior Backend Engineer at Contoso Logistics (fictional): " + INDEX["exp-2.d1"].text
    )
    assert label in html
    assert "exp-2.d1" not in html


def test_synthetic_profile_is_labelled_fictional() -> None:
    html = render()
    assert "fictional" in html
    assert DAY.isoformat() in html


def test_markup_in_company_name_is_escaped() -> None:
    brief = BRIEF.model_copy(update={"company_name": "<script>alert(1)</script>"})
    html = render(brief=brief)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script" not in html.lower()


def test_markup_in_report_text_is_escaped() -> None:
    html = render(make_report(introduction='<img src=x onerror="alert(1)">'))
    assert "<img" not in html
    assert "&lt;img" in html


def test_document_is_self_contained() -> None:
    html = render().lower()
    assert "<script" not in html
    assert not re.search(r"\son[a-z]+\s*=", html)
    assert "<link" not in html
    assert "@import" not in html
    assert "url(" not in html
    assert "<style>" in html


def test_print_styles_are_present() -> None:
    html = render()
    assert "@page { size: A4;" in html
    assert "print-color-adjust: exact" in html
    assert "break-inside: avoid" in html
    assert ".no-print { display: none; }" in html


def test_unsafe_link_schemes_are_not_rendered_as_links(monkeypatch: pytest.MonkeyPatch) -> None:
    # The schema already rejects such urls; this proves the renderer checks again.
    unsafe = Link.model_construct(label="Site", url="javascript:alert(1)")

    def fake_links(_self: Profile) -> list[Link]:
        return [unsafe]

    monkeypatch.setattr(Profile, "public_links", fake_links)
    profile = PROFILE.model_copy(deep=True)
    html = render_report(make_report(), BRIEF, profile, INDEX, DAY)
    assert 'href="javascript:' not in html
    assert "javascript:alert(1)" in html  # shown as inert text


@pytest.mark.parametrize("language", ["it", "en", "pt-BR", "EN"])
def test_html_lang_follows_the_report_language(language: str) -> None:
    html = render(make_report(language=language))
    assert f'<html lang="{language}">' in html


def test_language_defaults_to_english() -> None:
    assert make_report().language == "en"
    assert '<html lang="en">' in render()


@pytest.mark.parametrize(
    "invalid", ["", "x", "italiano!!", 'it"><script>', "english-language-code", "it_IT", " it"]
)
def test_invalid_language_falls_back_to_english(invalid: str) -> None:
    html = render(make_report(language=invalid))
    assert '<html lang="en">' in html
    assert "<script>" not in html
