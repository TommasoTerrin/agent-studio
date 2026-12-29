import base64
import io
import re
from pathlib import Path
from typing import Any, cast

import pytest
from PIL import Image

from app.profile import Profile, load_profile
from app.profile.cv import CvAssets, prepare_cv_assets
from app.profile.cv.render import render_cv
from app.profile.yaml_io import load_yaml_text, to_plain

PROFILES = Path(__file__).resolve().parents[2] / "profiles"
SYNTHETIC = PROFILES / "example.synthetic.yaml"


def _synthetic_data() -> dict[str, Any]:
    return cast("dict[str, Any]", to_plain(load_yaml_text(SYNTHETIC.read_text(encoding="utf-8"))))


def _render(data: dict[str, Any], assets: CvAssets | None = None, **kwargs: str) -> str:
    return render_cv(Profile.model_validate(data), assets or CvAssets(), **kwargs)


@pytest.fixture
def synthetic() -> Profile:
    return load_profile(SYNTHETIC)


def _text(html: str) -> str:
    body = html.split("<body>", 1)[1]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))


# --- 7.1 skeleton ---------------------------------------------------------------------------


def test_render_is_deterministic(synthetic: Profile) -> None:
    assert render_cv(synthetic, CvAssets()) == render_cv(synthetic, CvAssets())


def test_html_lang_from_profile() -> None:
    data = _synthetic_data()
    data["language"] = "it"
    assert '<html lang="it">' in _render(data)


def test_invalid_language_falls_back_to_en() -> None:
    # The schema rejects bad codes, so bypass it to prove the renderer defends itself.
    profile = Profile.model_validate(_synthetic_data()).model_copy(update={"language": "<x>"})
    assert '<html lang="en">' in render_cv(profile, CvAssets())


def test_no_scripts_or_event_handlers(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets()).lower()
    assert "<script" not in html
    assert not re.search(r"\son[a-z]+\s*=", html)
    assert "<link" not in html
    assert "@import" not in html


def test_all_resources_are_data_uris(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets())
    for value in re.findall(r'\bsrc="([^"]*)"', html):
        assert value.startswith("data:")
    urls = re.findall(r"url\(([^)]*)\)", html)
    assert urls
    assert all(u.startswith("data:") for u in urls)


def test_print_rules_present(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets())
    assert "@page { size: A4; margin: 0; }" in html
    assert "print-color-adjust: exact" in html
    assert "break-inside: avoid" in html
    assert "hyphens: manual" in html
    assert html.count('class="sheet ') == 2


# --- 7.2 header -----------------------------------------------------------------------------


def test_initials_when_no_photo(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets())
    assert '<span class="initials" aria-hidden="true">AE</span>' in html
    assert "<img" not in html


def test_photo_embedded_when_present(tmp_path: Path) -> None:
    Image.new("RGBA", (30, 40), (1, 2, 3, 255)).save(tmp_path / "me.png")
    data = _synthetic_data()
    data["identity"]["photo"] = "me.png"
    profile = Profile.model_validate(data)
    html = render_cv(profile, prepare_cv_assets(profile, tmp_path))
    images = re.findall(r"<img [^>]*>", html)
    assert len(images) == 1
    assert 'src="data:image/webp' in images[0]
    assert "me.png" not in html
    assert "initials" not in html.split("<style>")[0] + html.split("</style>")[1]
    assert base64.b64decode(re.search(r"base64,([^\"]+)", images[0]).group(1))  # type: ignore[union-attr]
    assert Image.open(
        io.BytesIO(base64.b64decode(re.search(r"base64,([^\"]+)", images[0]).group(1)))  # type: ignore[union-attr]
    ).size == (30, 40)


def test_contacts_rendered_and_absent_ones_omitted() -> None:
    data = _synthetic_data()
    html = _render(data)
    for expected in (
        "+1 555 0100",
        "alex@example.com",
        "LinkedIn: Alex Example",
        "Remote (Europe)",
    ):
        assert expected in html
    data["identity"]["contacts"] = {"email": "only@example.com"}
    html = _render(data)
    assert "only@example.com" in html
    assert "tel:" not in html
    assert "linkedin" not in html.lower().split("</style>")[1]
    assert "github.com" not in html


def test_tel_href_digits_only() -> None:
    data = _synthetic_data()
    data["identity"]["contacts"]["phone"] = "+39 (02) 123-4567"
    assert 'href="tel:+39021234567"' in _render(data)


def test_hrefs_are_only_profile_links(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets())
    allowed = {
        "tel:+15550100",
        "mailto:alex@example.com",
        "https://www.linkedin.com/in/example-alex",
        "https://github.com/example-alex",
        *(p.url for p in synthetic.projects if p.url),
    }
    hrefs = set(re.findall(r'href="([^"]*)"', html))
    assert hrefs
    assert hrefs <= allowed
    assert 'target="_blank" rel="noopener noreferrer"' in html


def test_synthetic_note_present_only_when_synthetic() -> None:
    data = _synthetic_data()
    assert "Fictional example profile" in _render(data)
    data["metadata"]["synthetic"] = False
    assert "Fictional example profile" not in _render(data)


# --- 7.3 body -------------------------------------------------------------------------------


def test_every_section_and_item_present(synthetic: Profile) -> None:
    text = _text(render_cv(synthetic, CvAssets()))
    for heading in (
        "Technical skills",
        "Selected AI projects",
        "Education",
        "Languages",
        "Professional experience &amp; R&amp;D".replace("&amp;", "&"),
        "AI R&D collaboration",
        "Software projects & open source",
        synthetic.practices.title if synthetic.practices else "",
    ):
        assert heading in text.replace("&amp;", "&")
    flat = text.replace("&amp;", "&")
    for e in synthetic.experience:
        assert e.org in flat
        assert e.role in flat
    for p in synthetic.projects:
        assert p.name in flat
    for g in synthetic.skill_groups:
        assert g.label in flat
        assert all(item in flat for item in g.items)
    for ed in synthetic.education:
        assert ed.degree in flat
        assert ed.institution in flat
    for lang in synthetic.languages:
        assert lang.name in flat


def test_reading_order(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets())
    positions = [
        html.index(marker)
        for marker in (
            'class="cell summary"',
            'class="cell experience"',
            'class="cell research"',
            'class="cell aiproj"',
            'class="cell skills"',
            'class="cell education"',
            'class="cell languages"',
            'class="cell software"',
            'class="cell practices"',
        )
    ]
    assert positions == sorted(positions)
    assert html.index(synthetic.summary.split()[0]) < html.index("Northwind Data")


def test_details_hidden() -> None:
    data = _synthetic_data()
    data["projects"][0]["details"].append({"id": "proj-1.d9", "text": "internal evidence only"})
    entry = data["experience"][0]
    entry["details"].append({"id": f"{entry['id']}.d9", "text": "also internal only"})
    html = _render(data)
    assert "internal evidence only" not in html
    assert "also internal only" not in html


def test_empty_research_section_omitted() -> None:
    data = _synthetic_data()
    data["experience"] = [e for e in data["experience"] if e["kind"] != "research_collaboration"]
    html = _render(data)
    assert "AI R&amp;D collaboration" not in html
    assert 'class="cell research"' not in html


def test_ongoing_period_reads_present(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets())
    assert "Mar 2023 \u2013 Present" in html
    assert "Sep 2017 \u2013 Feb 2020" in html


def test_italian_months_and_label_override_used() -> None:
    data = _synthetic_data()
    data["language"] = "it"
    data["labels"] = {"present": "Oggi", "education": "Formazione"}
    html = _render(data)
    assert "mar 2023 \u2013 Oggi" in html
    assert "Formazione" in html
    assert ">Education<" not in html


def test_markup_in_project_name_escaped() -> None:
    data = _synthetic_data()
    data["projects"][0]["name"] = "<script>alert(1)</script>"
    html = _render(data)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script" not in html.lower()


def test_page_two_omitted_without_content() -> None:
    data = _synthetic_data()
    data["projects"] = [p for p in data["projects"] if p["group"] != "software_oss"]
    data["practices"] = None
    html = _render(data)
    assert html.count('class="sheet ') == 1
    assert "sheet-2" not in html.split("</style>")[1]


# --- 7.4 overrides --------------------------------------------------------------------------


def test_overrides_applied(synthetic: Profile) -> None:
    html = render_cv(
        synthetic,
        CvAssets(),
        summary="A tailored summary for this role.",
        headline=synthetic.headline_options[1],
    )
    assert "A tailored summary for this role." in html
    assert synthetic.headline_options[1].replace("&", "&amp;") in html
    assert synthetic.summary.split(".")[0] not in html
    assert synthetic.identity.headline.replace("&", "&amp;") not in html


def test_unapproved_headline_rejected(synthetic: Profile) -> None:
    with pytest.raises(ValueError, match="headline"):
        render_cv(synthetic, CvAssets(), headline="Chief Wizard")


def test_override_summary_limits_enforced(synthetic: Profile) -> None:
    with pytest.raises(ValueError, match="summary"):
        render_cv(synthetic, CvAssets(), summary=" ".join(["w"] * 91))
    with pytest.raises(ValueError, match="summary"):
        render_cv(synthetic, CvAssets(), summary=("abcdefghi " * 70).strip())


# --- version marker in the title -----------------------------------------------------------

VERSION = "abc123def456"
EN_DASH = chr(0x2013)
MIDDLE_DOT = chr(0xB7)


def test_title_carries_version(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets(), version=VERSION)
    assert f"<title>{synthetic.identity.name} {EN_DASH} CV {MIDDLE_DOT} {VERSION}</title>" in html


def test_no_version_keeps_title(synthetic: Profile) -> None:
    html = render_cv(synthetic, CvAssets())
    assert f"<title>{synthetic.identity.name} {EN_DASH} CV</title>" in html
    assert render_cv(synthetic, CvAssets(), version=None) == html


def test_body_is_identical_with_and_without_version(synthetic: Profile) -> None:
    with_version = render_cv(synthetic, CvAssets(), version=VERSION)
    without_version = render_cv(synthetic, CvAssets())
    title = re.compile(r"<title>.*?</title>")
    assert title.sub("", with_version) == title.sub("", without_version)


def test_render_is_byte_identical_for_same_version(synthetic: Profile) -> None:
    assert render_cv(synthetic, CvAssets(), version=VERSION) == render_cv(
        synthetic, CvAssets(), version=VERSION
    )


def test_version_is_html_escaped(synthetic: Profile) -> None:
    # The token is a hex hash in practice; the template must still escape it.
    html = render_cv(synthetic, CvAssets(), version="<script>")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
