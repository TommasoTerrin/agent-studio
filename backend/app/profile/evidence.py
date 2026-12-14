"""Evidence index: resolves an id to its kind, human-readable label and text."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Literal, Self

from app.profile.schema import Detail, Profile

EvidenceKind = Literal["experience", "project", "skill_group", "detail"]


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    id: str
    kind: EvidenceKind
    label: str
    text: str
    parent_id: str | None = None


def _details(parent_id: str, parent_label: str, details: list[Detail]) -> Iterator[EvidenceItem]:
    for detail in details:
        yield EvidenceItem(
            detail.id, "detail", f"{parent_label}: {detail.text}", detail.text, parent_id
        )


def _items(profile: Profile) -> Iterator[EvidenceItem]:
    for e in profile.experience:
        label = f"{e.role} at {e.org}"
        yield EvidenceItem(e.id, "experience", label, e.description)
        yield from _details(e.id, label, e.details)
    for p in profile.projects:
        yield EvidenceItem(p.id, "project", p.name, p.description)
        yield from _details(p.id, p.name, p.details)
    for g in profile.skill_groups:
        text = "; ".join([", ".join(g.items), *([g.note] if g.note else [])])
        yield EvidenceItem(g.id, "skill_group", g.label, text)
        yield from _details(g.id, g.label, g.details)


class EvidenceIndex(Mapping[str, EvidenceItem]):
    """Education, languages and practices are readable in the prompt but are not evidence ids."""

    def __init__(self, items: Mapping[str, EvidenceItem]) -> None:
        self._items = dict(items)

    @classmethod
    def from_profile(cls, profile: Profile) -> Self:
        return cls({item.id: item for item in _items(profile)})

    def __getitem__(self, key: str) -> EvidenceItem:
        return self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)
