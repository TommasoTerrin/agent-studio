"""Generated, stable ids (design decision 5): never typed, never renumbered, never reused.

`new_detail_id` gives the next number above the highest ever used for that parent (live or retired).
`new_parent_id` builds `<kind>-<kebab slug>` and adds `-2`, `-3`… while the id collides with a live
or retired id.
"""

import unicodedata
from collections.abc import Iterable
from typing import Literal

ParentKind = Literal["exp", "proj", "skill"]

MAX_SLUG_LENGTH = 40
FALLBACK_SLUG = "item"


def _slug(label: str, limit: int = MAX_SLUG_LENGTH) -> str:
    """ASCII kebab slug of `label`, at most `limit` characters, never empty."""
    normalized = unicodedata.normalize("NFKD", label)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii").lower()
    pieces: list[str] = []
    current: list[str] = []
    for char in ascii_only:
        if char.isalnum():
            current.append(char)
        elif current:
            pieces.append("".join(current))
            current = []
    if current:
        pieces.append("".join(current))
    slug = "-".join(pieces)
    if len(slug) > limit:
        slug = slug[:limit].rstrip("-")
    return slug or FALLBACK_SLUG


def _detail_suffix(value: str, parent: str) -> int:
    """The number N of `<parent>.d<N>` in `value`, or 0 when `value` is not a detail of `parent`."""
    head, _, tail = value.partition(".")
    if head != parent or not tail.startswith("d") or not tail[1:].isdigit():
        return 0
    return int(tail[1:])


def new_detail_id(parent: str, live: Iterable[str], retired: Iterable[str]) -> str:
    """The next detail id for `parent`: one above the highest number ever used."""
    used = [*live, *retired]
    highest = max((_detail_suffix(value, parent) for value in used), default=0)
    return f"{parent}.d{highest + 1}"


def new_parent_id(kind: ParentKind, label: str, live: Iterable[str], retired: Iterable[str]) -> str:
    """A fresh `<kind>-<slug>` id, with a numeric suffix while it collides with a taken id."""
    taken = set(live) | set(retired)
    slug = _slug(label, MAX_SLUG_LENGTH)
    base = f"{kind}-{slug}"
    if base not in taken:
        return base
    suffix = 2
    while f"{base}-{suffix}" in taken:
        suffix += 1
    return f"{base}-{suffix}"
