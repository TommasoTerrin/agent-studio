"""The editable draft and `prepare_edit` (design decisions 4 and 5).

`EditableProfile` is the draft the editor sends: only the fields an administrator may change, with
the limits of `Profile`. `prepare_edit(tree, current, draft)` assigns ids to new items, retires the
ids of deleted ones, builds and validates the candidate `Profile`, merges it into the round-trip
YAML tree and lists the changed fields — the one function used by preview and save (restore builds
its `Prepared` in `restore.py`, keeping every field of the snapshot).
"""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)
from ruamel.yaml.error import MarkedYAMLError

from app.profile.editing.ids import ParentKind, new_detail_id, new_parent_id
from app.profile.editing.merge import Change, diff_profiles, merge_tree
from app.profile.schema import (
    MAX_DETAILS,
    MAX_EDUCATION,
    MAX_EXPERIENCE,
    MAX_HEADLINE_OPTIONS,
    MAX_LANGUAGES,
    MAX_PRACTICE_ITEMS,
    MAX_PROJECTS,
    MAX_SKILL_GROUPS,
    MAX_SKILL_ITEMS,
    DetailId,
    ItemId,
    Profile,
    YearMonth,
    check_http_url,
    check_summary,
)
from app.profile.yaml_io import dump_yaml, load_yaml_text, to_plain


@dataclass(frozen=True)
class Problem:
    """One invalid draft field: a JSON-path style location and a message without profile text."""

    loc: tuple[str | int, ...]
    msg: str


@dataclass(frozen=True)
class NewId:
    """An id generated for a new item: where the item sits in the draft and the id it received."""

    path: str
    id: str


@dataclass(frozen=True)
class Prepared:
    """The validated result of a draft: candidate profile, merged tree, changes and new ids."""

    profile: Profile
    retired_ids: list[str]
    new_ids: list[NewId]
    tree: object
    changes: list[Change]


class EditError(Exception):
    """The draft is invalid: `problems` lists every field path and message."""

    def __init__(self, problems: list[Problem]) -> None:
        super().__init__("invalid profile draft")
        self.problems = problems


class MergeError(Exception):
    """The merged YAML tree does not reproduce the validated profile: nothing may be written."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EditableDetail(_Strict):
    id: DetailId | None = None
    text: str = Field(min_length=1, max_length=500)


class EditableExperience(_Strict):
    id: ItemId | None = None
    kind: Literal["job", "research_collaboration"] = "job"
    org: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=200)
    start: YearMonth
    end: YearMonth | None = None
    description: str = Field(max_length=900)
    details: list[EditableDetail] = Field(
        default_factory=list[EditableDetail], max_length=MAX_DETAILS
    )


class EditableEducation(_Strict):
    """`badge` is not editable: it travels with its item, found through `source_index`."""

    source_index: int | None = Field(default=None, ge=0)
    """Position of this item in the saved profile; absent for a new item."""
    institution: str = Field(min_length=1, max_length=200)
    degree: str = Field(min_length=1, max_length=200)
    date: YearMonth


class EditableLanguage(_Strict):
    name: str = Field(min_length=1, max_length=60)
    level: str = Field(min_length=1, max_length=60)


class EditableSkillGroup(_Strict):
    id: ItemId | None = None
    label: str = Field(min_length=1, max_length=100)
    items: list[str] = Field(min_length=1, max_length=MAX_SKILL_ITEMS)
    note: str | None = Field(default=None, max_length=300)
    details: list[EditableDetail] = Field(
        default_factory=list[EditableDetail], max_length=MAX_DETAILS
    )


class EditableProject(_Strict):
    id: ItemId | None = None
    group: Literal["selected_ai", "software_oss"]
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=900)
    url: str | None = Field(default=None, max_length=500)
    details: list[EditableDetail] = Field(
        default_factory=list[EditableDetail], max_length=MAX_DETAILS
    )

    @field_validator("url")
    @classmethod
    def _url_http_only(cls, url: str | None) -> str | None:
        return None if url is None else check_http_url(url)


class EditablePractices(_Strict):
    title: str = Field(min_length=1, max_length=100)
    items: list[str] = Field(min_length=1, max_length=MAX_PRACTICE_ITEMS)


class EditableIdentity(_Strict):
    headline: str = Field(min_length=1, max_length=300)


class EditableProfile(_Strict):
    identity: EditableIdentity
    summary: str = Field(min_length=1)
    headline_options: list[str] = Field(min_length=1, max_length=MAX_HEADLINE_OPTIONS)
    experience: list[EditableExperience] = Field(
        default_factory=list[EditableExperience], max_length=MAX_EXPERIENCE
    )
    education: list[EditableEducation] = Field(
        default_factory=list[EditableEducation], max_length=MAX_EDUCATION
    )
    languages: list[EditableLanguage] = Field(
        default_factory=list[EditableLanguage], max_length=MAX_LANGUAGES
    )
    skill_groups: list[EditableSkillGroup] = Field(
        default_factory=list[EditableSkillGroup], max_length=MAX_SKILL_GROUPS
    )
    projects: list[EditableProject] = Field(
        default_factory=list[EditableProject], max_length=MAX_PROJECTS
    )
    practices: EditablePractices | None = None

    @field_validator("summary")
    @classmethod
    def _summary_limits(cls, text: str) -> str:
        return check_summary(text)

    @classmethod
    def from_profile(cls, profile: Profile) -> "EditableProfile":
        """The draft of a profile as loaded: the starting point for the editor and the tests."""
        return cls.model_validate(
            {
                "identity": {"headline": profile.identity.headline},
                "summary": profile.summary,
                "headline_options": list(profile.headline_options),
                "experience": [
                    {
                        "id": item.id,
                        "kind": item.kind,
                        "org": item.org,
                        "role": item.role,
                        "start": item.start,
                        "end": item.end,
                        "description": item.description,
                        "details": [{"id": d.id, "text": d.text} for d in item.details],
                    }
                    for item in profile.experience
                ],
                "education": [
                    {
                        "source_index": index,
                        "institution": item.institution,
                        "degree": item.degree,
                        "date": item.date,
                    }
                    for index, item in enumerate(profile.education)
                ],
                "languages": [
                    {"name": item.name, "level": item.level} for item in profile.languages
                ],
                "skill_groups": [
                    {
                        "id": item.id,
                        "label": item.label,
                        "items": list(item.items),
                        "note": item.note,
                        "details": [{"id": d.id, "text": d.text} for d in item.details],
                    }
                    for item in profile.skill_groups
                ],
                "projects": [
                    {
                        "id": item.id,
                        "group": item.group,
                        "name": item.name,
                        "description": item.description,
                        "url": item.url,
                        "details": [{"id": d.id, "text": d.text} for d in item.details],
                    }
                    for item in profile.projects
                ],
                "practices": (
                    None
                    if profile.practices is None
                    else {"title": profile.practices.title, "items": list(profile.practices.items)}
                ),
            }
        )


@dataclass
class _Entry:
    """One draft parent (experience, project or skill group) during id resolution."""

    index: int
    name: str
    kind: ParentKind
    label: str
    payload: dict[str, Any]
    drafts: list[EditableDetail]
    resolved_id: str | None = None
    details: list[tuple[str, str]] | None = None


def _entries(draft: EditableProfile) -> list[_Entry]:
    entries: list[_Entry] = []
    for index, item in enumerate(draft.experience):
        entries.append(
            _Entry(
                index,
                "experience",
                "exp",
                f"{item.org} {item.role}",
                item.model_dump(exclude={"id", "details"}),
                item.details,
            )
        )
    for index, project in enumerate(draft.projects):
        entries.append(
            _Entry(
                index,
                "projects",
                "proj",
                project.name,
                project.model_dump(exclude={"id", "details"}),
                project.details,
            )
        )
    for index, group in enumerate(draft.skill_groups):
        entries.append(
            _Entry(
                index,
                "skill_groups",
                "skill",
                group.label,
                group.model_dump(exclude={"id", "details"}),
                group.details,
            )
        )
    return entries


def prepare_edit(tree: object, current: Profile, draft: EditableProfile) -> Prepared:
    """Resolve the draft against `current`: ids, candidate profile, merged tree and changes."""
    entries = _entries(draft)
    origins = {name: {p.id: p for p in _current_list(current, name)} for name in _LIST_NAMES}
    problems: list[Problem] = []
    retired = list(current.metadata.retired_ids)
    retired_set = set(retired)

    for entry in entries:
        given = _given_id(draft, entry)
        if given is None:
            # A new parent has no live id yet, so no detail of it can carry one either.
            for position, detail in enumerate(entry.drafts):
                if detail.id is not None:
                    loc = (entry.name, entry.index, "details", position, "id")
                    problems.append(Problem(loc=loc, msg=f"unknown id {detail.id}"))
            entry.details = [("", detail.text) for detail in entry.drafts]
            continue
        live = origins[entry.name]
        if given not in live:
            problems.append(_bad_id(given, retired_set, (entry.name, entry.index, "id")))
            continue
        entry.resolved_id = given
        known_details = {detail.id for detail in live[given].details}
        resolved: list[tuple[str, str]] = []
        for position, detail in enumerate(entry.drafts):
            loc = (entry.name, entry.index, "details", position, "id")
            if detail.id is None:
                resolved.append(("", detail.text))
                continue
            if detail.id not in known_details:
                problems.append(_bad_id(detail.id, retired_set, loc))
                continue
            resolved.append((detail.id, detail.text))
        entry.details = resolved

    if problems:
        raise EditError(problems)

    new_retired = _newly_retired(current, entries)
    retired = [*retired, *(value for value in new_retired if value not in retired_set)]
    retired_set = set(retired)

    live_ids = {item.id for item in current.parents()}
    live_ids.update(detail.id for item in current.parents() for detail in item.details)
    new_ids: list[NewId] = []
    for entry in entries:
        if entry.resolved_id is None:
            entry.resolved_id = new_parent_id(entry.kind, entry.label, live_ids, retired_set)
            live_ids.add(entry.resolved_id)
            new_ids.append(NewId(path=f"{entry.name}.{entry.index}", id=entry.resolved_id))
        resolved_details: list[tuple[str, str]] = []
        for position, (detail_id, text) in enumerate(entry.details or []):
            if not detail_id:
                detail_id = new_detail_id(entry.resolved_id, live_ids, retired_set)
                live_ids.add(detail_id)
                path = f"{entry.name}.{entry.index}.details.{position}"
                new_ids.append(NewId(path=path, id=detail_id))
            resolved_details.append((detail_id, text))
        entry.details = resolved_details

    data = _candidate_data(current, draft, entries, retired)
    try:
        profile = Profile.model_validate(data)
    except ValidationError as exc:
        raise EditError(problems_from(exc)) from exc
    merged = merge_tree(tree, profile)
    _verify_merge(merged, profile)
    return Prepared(
        profile=profile,
        retired_ids=retired,
        new_ids=new_ids,
        tree=merged,
        changes=diff_profiles(current, profile),
    )


def _verify_merge(tree: object, profile: Profile) -> None:
    """Dump, re-parse and re-validate: a merge bug must never reach a file."""
    try:
        reparsed = Profile.model_validate(to_plain(load_yaml_text(dump_yaml(tree))))
    except (MarkedYAMLError, ValidationError) as exc:
        raise MergeError("the merged YAML does not validate") from exc
    if reparsed != profile:
        raise MergeError("the merged YAML does not match the validated profile")


_LIST_NAMES = ("experience", "projects", "skill_groups")


def _current_list(current: Profile, name: str) -> list[Any]:
    return list(getattr(current, name))


def _given_id(draft: EditableProfile, entry: _Entry) -> str | None:
    items = getattr(draft, entry.name)
    value = getattr(items[entry.index], "id", None)
    return value if isinstance(value, str) else None


def _bad_id(value: str, retired: set[str], loc: tuple[str | int, ...]) -> Problem:
    if value in retired:
        return Problem(loc=loc, msg=f"id {value} is retired")
    return Problem(loc=loc, msg=f"unknown id {value}")


def _newly_retired(current: Profile, entries: list[_Entry]) -> list[str]:
    removed: list[str] = []
    for name in _LIST_NAMES:
        kept = {entry.resolved_id: entry for entry in entries if entry.name == name}
        for item in _current_list(current, name):
            entry = kept.get(item.id)
            if entry is None:
                removed.append(item.id)
                removed.extend(detail.id for detail in item.details)
                continue
            surviving = {detail_id for detail_id, _ in entry.details or []}
            removed.extend(detail.id for detail in item.details if detail.id not in surviving)
    return removed


def _badge(current: Profile, index: int | None) -> str | None:
    if index is None or index >= len(current.education):
        return None
    return current.education[index].badge


def _candidate_data(
    current: Profile, draft: EditableProfile, entries: list[_Entry], retired: list[str]
) -> dict[str, Any]:
    by_list: dict[str, list[dict[str, Any]]] = {name: [] for name in _LIST_NAMES}
    for entry in entries:
        payload = dict(entry.payload)
        payload["id"] = entry.resolved_id
        payload["details"] = [
            {"id": detail_id, "text": text} for detail_id, text in entry.details or []
        ]
        by_list[entry.name].append(payload)
    data = current.model_dump()
    data["metadata"]["retired_ids"] = retired
    data["identity"]["headline"] = draft.identity.headline
    data["summary"] = draft.summary
    data["headline_options"] = list(draft.headline_options)
    data["experience"] = by_list["experience"]
    data["projects"] = by_list["projects"]
    data["skill_groups"] = by_list["skill_groups"]
    data["education"] = [
        {
            "institution": item.institution,
            "degree": item.degree,
            "date": item.date,
            "badge": _badge(current, item.source_index),
        }
        for item in draft.education
    ]
    data["languages"] = [{"name": item.name, "level": item.level} for item in draft.languages]
    data["practices"] = None if draft.practices is None else draft.practices.model_dump()
    return data


# Cross-field schema errors carry no location; the editor still needs a field path to mark.
_ROOT_LOC_HINTS: tuple[tuple[str, tuple[str | int, ...]], ...] = (
    ("identity.headline", ("identity", "headline")),
    ("identity.contacts", ("identity", "contacts")),
    ("headline_options", ("headline_options",)),
    ("metadata", ("metadata",)),
    ("experience ", ("experience",)),
    ("detail id ", ("experience",)),
    ("duplicate ids", ("experience",)),
)


def _root_loc(message: str) -> tuple[str | int, ...]:
    for prefix, loc in _ROOT_LOC_HINTS:
        if message.startswith(prefix):
            return loc
    return ()


def problems_from(exc: ValidationError) -> list[Problem]:
    problems: list[Problem] = []
    for error in exc.errors():
        message = str(error["msg"]).removeprefix("Value error, ")
        loc = tuple(error["loc"]) or _root_loc(message)
        problems.append(Problem(loc=loc, msg=message))
    return problems
