"""Deterministic HTML rendering of the candidate profile as a two-page A4 CV."""

import base64
import re
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.profile.cv.assets import CvAssets
from app.profile.schema import Experience, Profile, check_summary

_DIR = Path(__file__).parent
_TEMPLATES = _DIR / "templates"
_FONTS = _DIR / "assets" / "fonts"

_ENV = Environment(
    loader=FileSystemLoader(_TEMPLATES),
    autoescape=select_autoescape(["html", "j2"]),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)

_FONT_FACES = (
    ("Lato", 400, "lato-latin-400-normal.woff2"),
    ("Lato", 700, "lato-latin-700-normal.woff2"),
    ("Open Sans", 400, "open-sans-latin-400-normal.woff2"),
    ("Open Sans", 700, "open-sans-latin-700-normal.woff2"),
)


def _font_face_css() -> str:
    rules: list[str] = []
    for family, weight, filename in _FONT_FACES:
        encoded = base64.b64encode((_FONTS / filename).read_bytes()).decode("ascii")
        rules.append(
            f'@font-face {{ font-family: "{family}"; font-weight: {weight}; font-style: normal; '
            f'font-display: block; src: url(data:font/woff2;base64,{encoded}) format("woff2"); }}'
        )
    return "\n".join(rules)


_CSS = _font_face_css() + "\n" + (_TEMPLATES / "cv.css").read_text(encoding="utf-8")

_DEFAULT_LABELS = {
    "technical_skills": "Technical skills",
    "selected_ai_projects": "Selected AI projects",
    "education": "Education",
    "languages": "Languages",
    "experience": "Professional experience & R&D",
    "research_collaboration": "AI R&D collaboration",
    "software_projects": "Software projects & open source",
    "present": "Present",
}
_MONTHS = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "it": ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"],
}
_EN_DASH = chr(0x2013)
_LANG_CODE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")


@dataclass(frozen=True, slots=True)
class _ExperienceView:
    item: Experience
    period: str


def _html_lang(language: str) -> str:
    return language if _LANG_CODE.fullmatch(language) else "en"


def _format_month(value: str, language: str) -> str:
    months = _MONTHS.get(language.split("-")[0].lower(), _MONTHS["en"])
    year, month = value.split("-")
    return f"{months[int(month) - 1]} {year}"


def _initials(name: str) -> str:
    words = re.sub(r"\(.*?\)", "", name).split()
    return "".join(word[0].upper() for word in words[:2])


def _tel_href(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return f"tel:{'+' if phone.strip().startswith('+') else ''}{digits}"


def _period(experience: Experience, language: str, present: str) -> str:
    start = _format_month(experience.start, language)
    end = _format_month(experience.end, language) if experience.end else present
    return f"{start} {_EN_DASH} {end}"


def render_cv(
    profile: Profile,
    assets: CvAssets,
    *,
    summary: str | None = None,
    headline: str | None = None,
    version: str | None = None,
) -> str:
    """Same inputs always produce byte-identical HTML.

    ``headline`` must be one of the profile's headline options and ``summary`` must meet the summary
    limits; otherwise ``ValueError`` names the offending field. ``version`` (the profile file's
    version token) is only added to the document ``<title>``, never to the CV body.
    """
    if headline is not None and headline not in profile.headline_options:
        raise ValueError("headline must be one of the profile's headline options")
    if summary is not None:
        check_summary(summary)

    lang = _html_lang(profile.language)
    labels = {
        **_DEFAULT_LABELS,
        **{k: v for k, v in profile.labels.model_dump().items() if v is not None},
    }
    experiences = [
        _ExperienceView(e, _period(e, lang, labels["present"])) for e in profile.experience
    ]
    education = [
        {
            "item": ed,
            "date": _format_month(ed.date, lang),
            "badge": assets.badges.get(index),
        }
        for index, ed in enumerate(profile.education)
    ]
    software = [p for p in profile.projects if p.group == "software_oss"]
    contacts = profile.identity.contacts
    return _ENV.get_template("cv.html.j2").render(
        lang=lang,
        css=_CSS,
        profile=profile,
        identity=profile.identity,
        contacts=contacts,
        tel_href=_tel_href(contacts.phone) if contacts.phone else None,
        initials=_initials(profile.identity.name),
        version=version,
        photo=assets.photo,
        headline=headline if headline is not None else profile.identity.headline,
        summary=summary if summary is not None else profile.summary,
        labels=labels,
        jobs=[x for x in experiences if x.item.kind == "job"],
        research=[x for x in experiences if x.item.kind == "research_collaboration"],
        ai_projects=[p for p in profile.projects if p.group == "selected_ai"],
        software_projects=software,
        education=education,
        page_two=bool(software or profile.practices),
    )
