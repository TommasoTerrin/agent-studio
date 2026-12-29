r"""Merge a validated candidate profile into the round-trip YAML tree (design decision 4, step 3).

Mappings keep the position and the comments of every key that already exists; new keys are inserted
in the schema's field order. Lists of identified items (experience, projects, skill groups, details)
match by ``id``: the matched node (with its comments) is reused and new nodes are built in field
order. Lists without ids (headline options, education, languages, practices items, skill items) are
updated by position, replacing scalars in place.

`diff_profiles` produces the changed fields ({path, label, before, after}) shown before a save.
"""

from dataclasses import dataclass
from typing import Protocol, cast

from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import ScalarString

from app.profile.schema import Detail, Education, Experience, Language, Profile, Project, SkillGroup

_METADATA_KEYS = ("synthetic", "public", "version", "retired_ids")
_IDENTITY_KEYS = ("name", "headline", "photo", "contacts")
_DETAIL_KEYS = ("id", "text")
_EXPERIENCE_KEYS = ("id", "kind", "org", "role", "start", "end", "description", "details")
_PROJECT_KEYS = ("id", "group", "name", "description", "url", "details")
_SKILL_KEYS = ("id", "label", "items", "note", "details")
_EDUCATION_KEYS = ("institution", "degree", "date", "badge")
_LANGUAGE_KEYS = ("name", "level")
_PRACTICES_KEYS = ("title", "items")
_ORDERS: tuple[tuple[str, ...], ...] = (
    _METADATA_KEYS,
    _IDENTITY_KEYS,
    _DETAIL_KEYS,
    _EXPERIENCE_KEYS,
    _PROJECT_KEYS,
    _SKILL_KEYS,
    _EDUCATION_KEYS,
    _LANGUAGE_KEYS,
    _PRACTICES_KEYS,
)
_SECTION_ORDER = (
    "metadata",
    "language",
    "identity",
    "summary",
    "headline_options",
    "experience",
    "education",
    "languages",
    "skill_groups",
    "projects",
    "practices",
    "labels",
)

MapNode = dict[str, object]
SeqNode = list[object]


class _Insertable(Protocol):
    """ruamel's `CommentedMap.insert` is missing from the dict type it subclasses."""

    def insert(self, pos: int, key: str, value: object) -> None: ...


class _FormatInfo(Protocol):
    def set_block_style(self) -> None: ...


def _insert_at(mapping: MapNode, index: int, key: str, value: object) -> None:
    cast("_Insertable", mapping).insert(index, key, value)


@dataclass(frozen=True)
class Change:
    """One field that differs between the current profile and the draft."""

    path: str
    label: str
    before: str | None
    after: str | None


def set_retired_ids(tree: object, retired: list[str]) -> None:
    """Write `metadata.retired_ids`, leaving the key absent when there is nothing to record."""
    metadata = _mapping_child(_map(tree), "metadata")
    if retired or "retired_ids" in metadata:
        _set_strings(_sequence_child(metadata, "retired_ids"), retired)


def merge_tree(tree: object, candidate: Profile) -> object:
    """Merge `candidate` into the round-trip `tree` in place and return it."""
    root = _map(tree)
    set_retired_ids(root, list(candidate.metadata.retired_ids))
    _set_scalar(root, "summary", candidate.summary)
    identity = _mapping_child(root, "identity")
    _set_scalar(identity, "headline", candidate.identity.headline)
    _set_strings(_sequence_child(root, "headline_options"), list(candidate.headline_options))
    _merge_items(
        _sequence_child(root, "experience"),
        [_experience_payload(item) for item in candidate.experience],
        _EXPERIENCE_KEYS,
    )
    _merge_items(
        _sequence_child(root, "projects"),
        [_project_payload(item) for item in candidate.projects],
        _PROJECT_KEYS,
    )
    _merge_items(
        _sequence_child(root, "skill_groups"),
        [_skill_payload(item) for item in candidate.skill_groups],
        _SKILL_KEYS,
    )
    _merge_positional(
        _sequence_child(root, "education"),
        [_education_payload(item) for item in candidate.education],
        _EDUCATION_KEYS,
    )
    _merge_positional(
        _sequence_child(root, "languages"),
        [{"name": item.name, "level": item.level} for item in candidate.languages],
        _LANGUAGE_KEYS,
    )
    _merge_practices(root, candidate)
    return root


def _map(node: object) -> MapNode:
    return cast("MapNode", node)


def _seq(node: object) -> SeqNode:
    return cast("SeqNode", node)


def _details_payload(details: list[Detail]) -> list[dict[str, object]]:
    return [{"id": detail.id, "text": detail.text} for detail in details]


def _experience_payload(item: Experience) -> dict[str, object]:
    return {
        "id": item.id,
        "kind": item.kind,
        "org": item.org,
        "role": item.role,
        "start": item.start,
        "end": item.end,
        "description": item.description,
        "details": _details_payload(item.details),
    }


def _project_payload(item: Project) -> dict[str, object]:
    return {
        "id": item.id,
        "group": item.group,
        "name": item.name,
        "description": item.description,
        "url": item.url,
        "details": _details_payload(item.details),
    }


def _skill_payload(item: SkillGroup) -> dict[str, object]:
    return {
        "id": item.id,
        "label": item.label,
        "items": list(item.items),
        "note": item.note,
        "details": _details_payload(item.details),
    }


def _education_payload(item: Education) -> dict[str, object]:
    return {
        "institution": item.institution,
        "degree": item.degree,
        "date": item.date,
        "badge": item.badge,
    }


def _mapping_child(root: MapNode, key: str) -> MapNode:
    node = root.get(key)
    if isinstance(node, CommentedMap):
        return _map(node)
    _insert(root, key, CommentedMap())
    return _map(root[key])


def _sequence_child(root: MapNode, key: str) -> SeqNode:
    node = root.get(key)
    if isinstance(node, CommentedSeq):
        return _seq(node)
    _insert(root, key, CommentedSeq())
    return _seq(root[key])


def _insert(target: MapNode, key: str, value: object) -> None:
    """Insert `key` at its schema position: before the next schema key already present."""
    order = _order_for(key)
    for name in order[order.index(key) + 1 :]:
        if name in target:
            _insert_at(target, list(target.keys()).index(name), key, value)
            return
    target[key] = value


def _order_for(key: str) -> tuple[str, ...]:
    for order in _ORDERS:
        if key in order:
            return order
    return _SECTION_ORDER


def _same(current: object, value: object) -> bool:
    """Value equality that keeps `True`/`1` apart and works with ruamel's quoted scalars."""
    if isinstance(current, bool) != isinstance(value, bool):
        return False
    return bool(current == value)


def _restyled(current: object, value: object) -> object:
    """`value` written in the same scalar style (quoted, folded...) as the one it replaces."""
    if isinstance(current, ScalarString) and isinstance(value, str):
        return type(current)(value)
    return value


def _set_scalar(target: MapNode, key: str, value: object, fresh: bool = False) -> None:
    if key in target:
        if _same(target[key], value):
            # Untouched: keep the node, its quoting and its comments exactly as they were.
            return
        # Assign, never re-insert: an existing key keeps its place, comments and quoting.
        target[key] = _restyled(target[key], value)
        return
    elif not fresh and value is None:
        # An absent optional key stays absent: a no-op save must be byte-identical.
        return
    _insert(target, key, value)


def _set_strings(seq: SeqNode, values: list[str]) -> None:
    for index, value in enumerate(values):
        if index < len(seq):
            if seq[index] != value:
                seq[index] = _restyled(seq[index], value)
        else:
            seq.append(value)
    while len(seq) > len(values):
        del seq[-1]


def _apply_mapping(
    target: MapNode, values: dict[str, object], keys: tuple[str, ...], fresh: bool = False
) -> None:
    for key in keys:
        if key in ("details", "items"):
            continue
        _set_scalar(target, key, values[key], fresh)
    if "items" in keys:
        existing = target.get("items")
        strings = [str(value) for value in _list(values["items"])]
        if isinstance(existing, CommentedSeq):
            _set_strings(_seq(existing), strings)
        else:
            _insert(target, "items", CommentedSeq(strings))
    if "details" in keys:
        _set_details(target, _details(values["details"]), fresh)


def _list(value: object) -> list[object]:
    return cast("list[object]", value)


def _details(value: object) -> list[dict[str, object]]:
    return cast("list[dict[str, object]]", value)


def _set_details(node: MapNode, details: list[dict[str, object]], fresh: bool = False) -> None:
    existing = node.get("details")
    if isinstance(existing, CommentedSeq):
        _merge_items(existing, details, _DETAIL_KEYS)
        return
    if not fresh and not details:
        # `details` is optional in the schema: do not add an empty list to an untouched file.
        return
    created = CommentedSeq()
    _insert(node, "details", created)
    _merge_items(created, details, _DETAIL_KEYS)


def _new_node() -> MapNode:
    # A CommentedMap is a dict subclass; plain dicts would lose comment handling, so keep the class.
    return _map(CommentedMap())


def _merge_items(node: object, items: list[dict[str, object]], keys: tuple[str, ...]) -> None:
    """Match by id, reuse the matched nodes (and their comments) and take the draft's order."""
    seq = _seq(node)
    existing: dict[str, MapNode] = {}
    for child in seq:
        if isinstance(child, CommentedMap):
            mapping = _map(cast("object", child))
            item_id = mapping.get("id")
            if isinstance(item_id, str):
                existing[item_id] = mapping
    rebuilt: list[object] = []
    for item in items:
        item_id = str(item["id"])
        matched = existing.get(item_id)
        target = matched if matched is not None else _new_node()
        _apply_mapping(target, item, keys, fresh=matched is None)
        rebuilt.append(target)
    if rebuilt and _is_flow(node):
        # An empty `details: []` that gains items becomes a block list: flow style is unsupported.
        _set_block_style(node)
    _replace_items(seq, rebuilt)


def _is_flow(node: object) -> bool:
    format_info = cast("object", getattr(node, "fa", None))
    flow_style = cast("object", getattr(format_info, "flow_style", None))
    return bool(flow_style()) if callable(flow_style) else False


def _set_block_style(node: object) -> None:
    cast("_FormatInfo", getattr(node, "fa", None)).set_block_style()


def _replace_items(seq: SeqNode, items: list[object]) -> None:
    while len(seq) > len(items):
        del seq[-1]
    for index, item in enumerate(items):
        if index < len(seq):
            seq[index] = item
        else:
            seq.append(item)


def _merge_positional(seq: SeqNode, items: list[dict[str, object]], keys: tuple[str, ...]) -> None:
    while len(seq) > len(items):
        del seq[-1]
    for index, item in enumerate(items):
        if index < len(seq) and isinstance(seq[index], CommentedMap):
            _apply_mapping(_map(seq[index]), item, keys)
        else:
            fresh = _new_node()
            _apply_mapping(fresh, item, keys, fresh=True)
            if index < len(seq):
                seq[index] = fresh
            else:
                seq.append(fresh)


def _merge_practices(root: MapNode, candidate: Profile) -> None:
    node = root.get("practices")
    if candidate.practices is None:
        if "practices" in root:
            del root["practices"]
        return
    payload: dict[str, object] = {
        "title": candidate.practices.title,
        "items": list(candidate.practices.items),
    }
    if isinstance(node, CommentedMap):
        _apply_mapping(_map(node), payload, _PRACTICES_KEYS)
        return
    new_practices = _new_node()
    _apply_mapping(new_practices, payload, _PRACTICES_KEYS, fresh=True)
    _insert(root, "practices", new_practices)


def diff_profiles(current: Profile, candidate: Profile) -> list[Change]:
    """Every field that differs, in reading order: headline, summary, then each section."""
    changes: list[Change] = []
    _change(changes, "language", "Language of the CV", current.language, candidate.language)
    _change(changes, "identity.name", "Name", current.identity.name, candidate.identity.name)
    _change(changes, "identity.photo", "Photo", current.identity.photo, candidate.identity.photo)
    _diff_fields(
        changes,
        "identity.contacts",
        "Contact",
        current.identity.contacts.model_dump(),
        candidate.identity.contacts.model_dump(),
    )
    _diff_fields(
        changes, "labels", "Label", current.labels.model_dump(), candidate.labels.model_dump()
    )
    _change(
        changes,
        "identity.headline",
        "Headline",
        current.identity.headline,
        candidate.identity.headline,
    )
    _change(changes, "summary", "Summary", current.summary, candidate.summary)
    _diff_strings(
        changes,
        "headline_options",
        "Headline option",
        list(current.headline_options),
        list(candidate.headline_options),
    )
    _diff_experiences(changes, current.experience, candidate.experience)
    _diff_projects(changes, current.projects, candidate.projects)
    _diff_skill_groups(changes, current.skill_groups, candidate.skill_groups)
    _diff_education(changes, current.education, candidate.education)
    _diff_languages(changes, current.languages, candidate.languages)
    _diff_practices(changes, current, candidate)
    return changes


def _change(
    changes: list[Change], path: str, label: str, before: str | None, after: str | None
) -> None:
    if before != after:
        changes.append(Change(path=path, label=label, before=before, after=after))


def _diff_fields(
    changes: list[Change],
    path: str,
    label: str,
    before: dict[str, str | None],
    after: dict[str, str | None],
) -> None:
    for name, old in before.items():
        _change(changes, f"{path}.{name}", f"{label} — {name}", old, after.get(name))


def _diff_strings(
    changes: list[Change], path: str, label: str, before: list[str], after: list[str]
) -> None:
    for index in range(max(len(before), len(after))):
        old = before[index] if index < len(before) else None
        new = after[index] if index < len(after) else None
        _change(changes, f"{path}[{index}]", f"{label} {index + 1}", old, new)


def _diff_order(changes: list[Change], name: str, before: list[str], after: list[str]) -> None:
    if before != after:
        _change(
            changes,
            name,
            f"{name.replace('_', ' ').title()} order",
            ", ".join(before),
            ", ".join(after),
        )


def _diff_details(
    changes: list[Change],
    name: str,
    item_id: str,
    title: str,
    before: list[Detail],
    after: list[Detail],
) -> None:
    before_by_id = {detail.id: detail for detail in before}
    after_ids = {detail.id for detail in after}
    _diff_order(
        changes,
        f"{name}[{item_id}].details",
        [detail.id for detail in before],
        [detail.id for detail in after],
    )
    for detail in after:
        old = before_by_id.get(detail.id)
        path = f"{name}[{item_id}].details[{detail.id}]"
        if old is None:
            _change(changes, path, f"{title} — new detail", None, detail.text)
        else:
            _change(changes, f"{path}.text", f"{title} — detail", old.text, detail.text)
    for detail in before:
        if detail.id not in after_ids:
            path = f"{name}[{item_id}].details[{detail.id}]"
            _change(changes, path, f"{title} — deleted detail", detail.text, None)


def _diff_experiences(
    changes: list[Change], before: list[Experience], after: list[Experience]
) -> None:
    _diff_order(changes, "experience", [item.id for item in before], [item.id for item in after])
    before_by_id = {item.id: item for item in before}
    after_ids = {item.id for item in after}
    for item in after:
        title = f"{item.org} · {item.role}"
        old = before_by_id.get(item.id)
        if old is None:
            _change(changes, f"experience[{item.id}]", f"New experience: {title}", None, title)
            continue
        prefix = f"experience[{item.id}]"
        _change(changes, f"{prefix}.kind", f"{title} — kind", old.kind, item.kind)
        _change(changes, f"{prefix}.org", f"{title} — org", old.org, item.org)
        _change(changes, f"{prefix}.role", f"{title} — role", old.role, item.role)
        _change(changes, f"{prefix}.start", f"{title} — start", old.start, item.start)
        _change(changes, f"{prefix}.end", f"{title} — end", old.end, item.end)
        _change(
            changes,
            f"{prefix}.description",
            f"{title} — description",
            old.description,
            item.description,
        )
        _diff_details(changes, "experience", item.id, title, old.details, item.details)
    for item in before:
        if item.id not in after_ids:
            title = f"{item.org} · {item.role}"
            _change(changes, f"experience[{item.id}]", f"Deleted experience: {title}", title, None)


def _diff_projects(changes: list[Change], before: list[Project], after: list[Project]) -> None:
    _diff_order(changes, "projects", [item.id for item in before], [item.id for item in after])
    before_by_id = {item.id: item for item in before}
    after_ids = {item.id for item in after}
    for item in after:
        old = before_by_id.get(item.id)
        if old is None:
            _change(changes, f"projects[{item.id}]", f"New project: {item.name}", None, item.name)
            continue
        prefix = f"projects[{item.id}]"
        _change(changes, f"{prefix}.group", f"{item.name} — group", old.group, item.group)
        _change(changes, f"{prefix}.name", f"{item.name} — name", old.name, item.name)
        _change(
            changes,
            f"{prefix}.description",
            f"{item.name} — description",
            old.description,
            item.description,
        )
        _change(changes, f"{prefix}.url", f"{item.name} — url", old.url, item.url)
        _diff_details(changes, "projects", item.id, item.name, old.details, item.details)
    for item in before:
        if item.id not in after_ids:
            _change(
                changes, f"projects[{item.id}]", f"Deleted project: {item.name}", item.name, None
            )


def _diff_skill_groups(
    changes: list[Change], before: list[SkillGroup], after: list[SkillGroup]
) -> None:
    _diff_order(changes, "skill_groups", [item.id for item in before], [item.id for item in after])
    before_by_id = {item.id: item for item in before}
    after_ids = {item.id for item in after}
    for item in after:
        title = f"Skill group: {item.label}"
        old = before_by_id.get(item.id)
        if old is None:
            _change(changes, f"skill_groups[{item.id}]", f"New {title}", None, item.label)
            continue
        prefix = f"skill_groups[{item.id}]"
        _change(changes, f"{prefix}.label", f"{title} — label", old.label, item.label)
        _change(changes, f"{prefix}.note", f"{title} — note", old.note, item.note)
        _diff_strings(
            changes, f"{prefix}.items", f"{title} — skill", list(old.items), list(item.items)
        )
        _diff_details(changes, "skill_groups", item.id, title, old.details, item.details)
    for item in before:
        if item.id not in after_ids:
            title = f"Skill group: {item.label}"
            _change(changes, f"skill_groups[{item.id}]", f"Deleted {title}", item.label, None)


def _diff_education(changes: list[Change], before: list[Education], after: list[Education]) -> None:
    for index in range(max(len(before), len(after))):
        old = before[index] if index < len(before) else None
        new = after[index] if index < len(after) else None
        label = f"Education {index + 1}"
        if old is None or new is None:
            side = old if old is not None else new
            summary = None if side is None else f"{side.institution} · {side.degree}"
            _change(
                changes,
                f"education[{index}]",
                label,
                None if old is None else summary,
                None if new is None else summary,
            )
            continue
        prefix = f"education[{index}]"
        _change(
            changes,
            f"{prefix}.institution",
            f"{label} — institution",
            old.institution,
            new.institution,
        )
        _change(changes, f"{prefix}.degree", f"{label} — degree", old.degree, new.degree)
        _change(changes, f"{prefix}.date", f"{label} — date", old.date, new.date)
        _change(changes, f"{prefix}.badge", f"{label} — badge", old.badge, new.badge)


def _diff_languages(changes: list[Change], before: list[Language], after: list[Language]) -> None:
    for index in range(max(len(before), len(after))):
        old = before[index] if index < len(before) else None
        new = after[index] if index < len(after) else None
        label = f"Language {index + 1}"
        if old is None or new is None:
            side = old if old is not None else new
            summary = None if side is None else f"{side.name} · {side.level}"
            _change(
                changes,
                f"languages[{index}]",
                label,
                None if old is None else summary,
                None if new is None else summary,
            )
            continue
        prefix = f"languages[{index}]"
        _change(changes, f"{prefix}.name", f"{label} — name", old.name, new.name)
        _change(changes, f"{prefix}.level", f"{label} — level", old.level, new.level)


def _diff_practices(changes: list[Change], current: Profile, candidate: Profile) -> None:
    old = current.practices
    new = candidate.practices
    if old is None and new is None:
        return
    if old is None or new is None:
        _change(
            changes,
            "practices",
            "Practices",
            None if old is None else old.title,
            None if new is None else new.title,
        )
        return
    _change(changes, "practices.title", "Practices title", old.title, new.title)
    _diff_strings(changes, "practices.items", "Practice", list(old.items), list(new.items))
