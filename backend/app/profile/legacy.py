"""Candidate profile: the single source of truth every generated statement must trace back to."""

from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

SAFE_LINK_SCHEMES = frozenset({"http", "https", "mailto"})

EvidenceKind = Literal["experience", "project", "achievement", "education", "certification"]


class ProfileError(Exception):
    """The profile file is missing or invalid. The message names the problem."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Metadata(_Strict):
    synthetic: bool = False
    version: int = 1


class Link(_Strict):
    label: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1, max_length=500)

    @field_validator("url")
    @classmethod
    def _safe_scheme(cls, url: str) -> str:
        # Links are public (GET /profile/public) and rendered as href: no javascript:, data:...
        if urlparse(url).scheme.lower() not in SAFE_LINK_SCHEMES:
            raise ValueError("url must use http, https or mailto")
        return url


class Candidate(_Strict):
    name: str = Field(min_length=1, max_length=200)
    headline: str = Field(min_length=1, max_length=300)
    location: str = Field(max_length=200)
    summary: str = Field(max_length=2000)
    links: list[Link] = Field(default_factory=list[Link], max_length=10)


class Skill(_Strict):
    name: str = Field(min_length=1, max_length=100)
    level: str | None = Field(default=None, max_length=50)
    evidence: list[str] = Field(default_factory=list, max_length=20)


class Experience(_Strict):
    id: str = Field(min_length=1, max_length=50)
    company: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=200)
    start: str = Field(max_length=20)
    end: str | None = Field(default=None, max_length=20)
    summary: str = Field(max_length=2000)
    highlights: list[str] = Field(default_factory=list, max_length=15)


class Project(_Strict):
    id: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=2000)
    url: str | None = Field(default=None, max_length=500)


class Achievement(_Strict):
    id: str = Field(min_length=1, max_length=50)
    text: str = Field(min_length=1, max_length=1000)
    experience_id: str | None = Field(default=None, max_length=50)


class Education(_Strict):
    id: str = Field(min_length=1, max_length=50)
    institution: str = Field(min_length=1, max_length=200)
    degree: str = Field(min_length=1, max_length=200)
    period: str | None = Field(default=None, max_length=50)


class Certification(_Strict):
    id: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    issuer: str = Field(default="", max_length=200)
    year: str | None = Field(default=None, max_length=10)


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    id: str
    kind: EvidenceKind
    label: str
    text: str


class CandidateProfile(_Strict):
    metadata: Metadata = Field(default_factory=Metadata)
    candidate: Candidate
    skills: list[Skill] = Field(default_factory=list[Skill], max_length=100)
    experiences: list[Experience] = Field(default_factory=list[Experience], max_length=30)
    projects: list[Project] = Field(default_factory=list[Project], max_length=30)
    achievements: list[Achievement] = Field(default_factory=list[Achievement], max_length=60)
    education: list[Education] = Field(default_factory=list[Education], max_length=10)
    certifications: list[Certification] = Field(default_factory=list[Certification], max_length=20)

    def items(self) -> Iterator[EvidenceItem]:
        for e in self.experiences:
            yield EvidenceItem(
                e.id, "experience", f"{e.role} at {e.company}", " ".join([e.summary, *e.highlights])
            )
        for p in self.projects:
            yield EvidenceItem(p.id, "project", p.name, p.description)
        for a in self.achievements:
            yield EvidenceItem(a.id, "achievement", a.text, a.text)
        for ed in self.education:
            yield EvidenceItem(ed.id, "education", f"{ed.degree}, {ed.institution}", ed.degree)
        for c in self.certifications:
            label = f"{c.name} ({c.issuer})" if c.issuer else c.name
            yield EvidenceItem(c.id, "certification", label, c.name)

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        counts = Counter(item.id for item in self.items())
        duplicates = sorted(i for i, n in counts.items() if n > 1)
        if duplicates:
            raise ValueError(f"duplicate ids: {', '.join(duplicates)}")
        experience_ids = {e.id for e in self.experiences}
        for a in self.achievements:
            if a.experience_id is not None and a.experience_id not in experience_ids:
                raise ValueError(
                    f"achievement {a.id} references unknown experience {a.experience_id}"
                )
        for s in self.skills:
            for ref in s.evidence:
                if ref not in counts:
                    raise ValueError(f"skill '{s.name}' references unknown evidence id {ref}")
        return self


class EvidenceIndex(Mapping[str, EvidenceItem]):
    """Resolves an evidence id to its kind, human-readable label and text."""

    def __init__(self, items: Mapping[str, EvidenceItem]) -> None:
        self._items = dict(items)

    @classmethod
    def from_profile(cls, profile: CandidateProfile) -> Self:
        return cls({item.id: item for item in profile.items()})

    def __getitem__(self, key: str) -> EvidenceItem:
        return self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


def _yaml_where(exc: yaml.YAMLError) -> str:
    """Position and problem only: PyYAML's own message quotes the offending profile line."""
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None) or "syntax error"
    if mark is None:
        return problem
    return f"line {mark.line + 1}, column {mark.column + 1}: {problem}"


def load_profile(path: str | Path) -> CandidateProfile:
    """Load and validate a profile. Raises `ProfileError` naming the problem."""
    file = Path(path)
    try:
        raw = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ProfileError(f"candidate profile not found: {file}") from None
    except OSError as exc:
        raise ProfileError(f"candidate profile unreadable: {file} ({exc.strerror})") from None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ProfileError(
            f"candidate profile is not valid YAML: {file} ({_yaml_where(exc)})"
        ) from None
    if not isinstance(data, dict):
        raise ProfileError(f"candidate profile must be a YAML mapping: {file}")
    try:
        return CandidateProfile.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'profile'}: {e['msg']}" for e in exc.errors()
        )
        raise ProfileError(f"candidate profile invalid ({file}): {problems}") from None
