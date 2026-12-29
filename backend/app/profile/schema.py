"""Candidate profile schema version 2: one validated model for the CV and the evidence index."""

from collections import Counter
from collections.abc import Iterator
from typing import Annotated, Literal, Self
from urllib.parse import urlparse

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

MAX_SUMMARY_WORDS = 90
MAX_SUMMARY_CHARS = 650
MAX_HEADLINE_OPTIONS = 10
MAX_EXPERIENCE = 12
MAX_EDUCATION = 6
MAX_LANGUAGES = 8
MAX_SKILL_GROUPS = 10
MAX_SKILL_ITEMS = 20
MAX_PROJECTS = 16
MAX_DETAILS = 10
MAX_PRACTICE_ITEMS = 8

ItemId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=50)]
DetailId = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*\.[a-z0-9-]+$", max_length=70)
]
YearMonth = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
Phone = Annotated[str, StringConstraints(pattern=r"^[+0-9 ().-]{5,30}$")]
LanguageCode = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$", max_length=20)
]


def check_summary(text: str) -> str:
    """Return ``text`` if it fits the summary limits, else raise ``ValueError`` naming 'summary'."""
    words = len(text.split())
    if words > MAX_SUMMARY_WORDS:
        raise ValueError(f"summary has {words} words, the limit is {MAX_SUMMARY_WORDS}")
    if len(text) > MAX_SUMMARY_CHARS:
        raise ValueError(f"summary has {len(text)} characters, the limit is {MAX_SUMMARY_CHARS}")
    return text


def check_http_url(url: str) -> str:
    # Links are rendered as href and exposed publicly: no javascript:, data:, mailto: ...
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("url must be an http or https link")
    return url


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Link(_Strict):
    label: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1, max_length=500)

    @field_validator("url")
    @classmethod
    def _http_only(cls, url: str) -> str:
        return check_http_url(url)


RetiredId = ItemId | DetailId


class Metadata(_Strict):
    synthetic: bool = False
    public: bool = False
    version: Literal[2] = 2
    retired_ids: list[RetiredId] = Field(default_factory=list[RetiredId], max_length=1000)


class Contacts(_Strict):
    phone: Phone | None = None
    email: EmailStr | None = None
    linkedin: Link | None = None
    github: str | None = Field(default=None, max_length=500)
    location: str | None = Field(default=None, max_length=200)

    @field_validator("github")
    @classmethod
    def _github_http_only(cls, url: str | None) -> str | None:
        return None if url is None else check_http_url(url)


class Identity(_Strict):
    name: str = Field(min_length=1, max_length=200)
    headline: str = Field(min_length=1, max_length=300)
    photo: str | None = Field(default=None, max_length=300)
    contacts: Contacts = Field(default_factory=Contacts)


class Detail(_Strict):
    """Hidden evidence: never rendered on the CV, addressable by id."""

    id: DetailId
    text: str = Field(min_length=1, max_length=500)


def _details() -> list[Detail]:
    return []


class Experience(_Strict):
    id: ItemId
    kind: Literal["job", "research_collaboration"] = "job"
    org: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=200)
    start: YearMonth
    end: YearMonth | None = None
    description: str = Field(max_length=900)
    details: list[Detail] = Field(default_factory=_details, max_length=MAX_DETAILS)


class Education(_Strict):
    institution: str = Field(min_length=1, max_length=200)
    degree: str = Field(min_length=1, max_length=200)
    date: YearMonth
    badge: str | None = Field(default=None, max_length=300)


class Language(_Strict):
    name: str = Field(min_length=1, max_length=60)
    level: str = Field(min_length=1, max_length=60)


class SkillGroup(_Strict):
    id: ItemId
    label: str = Field(min_length=1, max_length=100)
    items: list[Annotated[str, StringConstraints(min_length=1, max_length=60)]] = Field(
        min_length=1, max_length=MAX_SKILL_ITEMS
    )
    note: str | None = Field(default=None, max_length=300)
    details: list[Detail] = Field(default_factory=_details, max_length=MAX_DETAILS)


class Project(_Strict):
    id: ItemId
    group: Literal["selected_ai", "software_oss"]
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=900)
    url: str | None = Field(default=None, max_length=500)
    details: list[Detail] = Field(default_factory=_details, max_length=MAX_DETAILS)

    @field_validator("url")
    @classmethod
    def _url_http_only(cls, url: str | None) -> str | None:
        return None if url is None else check_http_url(url)


class Practices(_Strict):
    title: str = Field(min_length=1, max_length=100)
    items: list[Annotated[str, StringConstraints(min_length=1, max_length=300)]] = Field(
        min_length=1, max_length=MAX_PRACTICE_ITEMS
    )


class Labels(_Strict):
    """Optional overrides of the built-in (English) headings and the 'present' word."""

    technical_skills: str | None = Field(default=None, max_length=100)
    selected_ai_projects: str | None = Field(default=None, max_length=100)
    education: str | None = Field(default=None, max_length=100)
    languages: str | None = Field(default=None, max_length=100)
    experience: str | None = Field(default=None, max_length=100)
    research_collaboration: str | None = Field(default=None, max_length=100)
    software_projects: str | None = Field(default=None, max_length=100)
    present: str | None = Field(default=None, max_length=30)


class Profile(_Strict):
    metadata: Metadata = Field(default_factory=Metadata)
    language: LanguageCode = "en"
    identity: Identity
    summary: str = Field(min_length=1)
    headline_options: list[Annotated[str, StringConstraints(min_length=1, max_length=300)]] = Field(
        min_length=1, max_length=MAX_HEADLINE_OPTIONS
    )
    experience: list[Experience] = Field(
        default_factory=list[Experience], max_length=MAX_EXPERIENCE
    )
    education: list[Education] = Field(default_factory=list[Education], max_length=MAX_EDUCATION)
    languages: list[Language] = Field(default_factory=list[Language], max_length=MAX_LANGUAGES)
    skill_groups: list[SkillGroup] = Field(
        default_factory=list[SkillGroup], max_length=MAX_SKILL_GROUPS
    )
    projects: list[Project] = Field(default_factory=list[Project], max_length=MAX_PROJECTS)
    practices: Practices | None = None
    labels: Labels = Field(default_factory=Labels)

    @field_validator("summary")
    @classmethod
    def _summary_limits(cls, text: str) -> str:
        return check_summary(text)

    def parents(self) -> Iterator[Experience | SkillGroup | Project]:
        yield from self.experience
        yield from self.projects
        yield from self.skill_groups

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.metadata.public and self.metadata.synthetic:
            raise ValueError("metadata: a profile cannot be both public and synthetic")
        if self.metadata.public:
            contacts = self.identity.contacts
            for field in ("phone", "email", "location"):
                if getattr(contacts, field) is not None:
                    raise ValueError(
                        f"identity.contacts.{field}: a public profile cannot contain it"
                    )
        if len(set(self.headline_options)) != len(self.headline_options):
            raise ValueError("headline_options must be unique")
        if self.identity.headline not in self.headline_options:
            raise ValueError("identity.headline must be one of headline_options")
        ids: list[str] = []
        for parent in self.parents():
            ids.append(parent.id)
            for detail in parent.details:
                if not detail.id.startswith(f"{parent.id}."):
                    raise ValueError(f"detail id {detail.id} must start with '{parent.id}.'")
                ids.append(detail.id)
        duplicates = sorted(i for i, n in Counter(ids).items() if n > 1)
        if duplicates:
            raise ValueError(f"duplicate ids: {', '.join(duplicates)}")
        retired = [i for i in self.metadata.retired_ids if i in set(ids)]
        if retired:
            raise ValueError(f"a live id is also retired: {', '.join(retired)}")
        for exp in self.experience:
            if exp.end is not None and exp.start > exp.end:
                raise ValueError(f"experience {exp.id} starts after it ends")
        return self

    def public_links(self) -> list[Link]:
        """LinkedIn and GitHub as label/url pairs (the only links shown publicly)."""
        links: list[Link] = []
        contacts = self.identity.contacts
        if contacts.linkedin is not None:
            links.append(contacts.linkedin)
        if contacts.github is not None:
            links.append(Link(label="GitHub", url=contacts.github))
        return links
