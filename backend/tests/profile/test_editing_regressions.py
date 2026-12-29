"""Regressions found by the final review of cv-editing."""

from collections.abc import Callable
from difflib import unified_diff
from pathlib import Path
from typing import Any, cast

import pytest

from app.profile.editing.history import History
from app.profile.editing.merge import diff_profiles
from app.profile.editing.models import EditableProfile, Prepared, prepare_edit
from app.profile.editing.restore import prepare_restore
from app.profile.editing.writer import ProfileWriteError, ProfileWriter
from app.profile.loader import ProfileError, load_profile
from app.profile.schema import Profile
from app.profile.store import ProfileStore, file_version
from app.profile.yaml_io import dump_yaml, load_yaml_text, to_plain

SYNTHETIC = Path(__file__).resolve().parents[2] / "profiles" / "example.synthetic.yaml"


def _read(path: Path) -> bytes:
    return path.read_bytes()


def _profile_of(text: str) -> Profile:
    return Profile.model_validate(to_plain(load_yaml_text(text)))


def _prepared(text: str, mutate: Callable[[dict[str, Any]], object]) -> Prepared:
    profile = _profile_of(text)
    payload: dict[str, Any] = EditableProfile.from_profile(profile).model_dump()
    mutate(payload)
    return prepare_edit(load_yaml_text(text), profile, EditableProfile.model_validate(payload))


def _changed_lines(before: str, after: str) -> list[str]:
    diff = unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
    return [line for line in diff if line[:1] in "+-" and line[:3] not in ("+++", "---")]


def _mapping_keys(text: str) -> list[list[str]]:
    """The key order of every mapping in the document, in document order."""
    found: list[list[str]] = []

    def visit(node: object) -> None:
        if isinstance(node, dict):
            mapping = cast("dict[str, object]", node)
            found.append(list(mapping))
            for value in mapping.values():
                visit(value)
        elif isinstance(node, list):
            for value in cast("list[object]", node):
                visit(value)

    visit(load_yaml_text(text))
    return found


def test_changed_fields_keep_their_place_and_quoting() -> None:
    text = SYNTHETIC.read_text(encoding="utf-8")

    def edit(payload: dict[str, Any]) -> None:
        payload["summary"] = "A new summary."
        payload["experience"][0]["org"] = "Another Organisation"
        payload["experience"][0]["description"] = "Another description."
        payload["education"][0]["date"] = "2016-07"

    after = dump_yaml(_prepared(text, edit).tree)

    assert _mapping_keys(after) == _mapping_keys(text)
    assert '    date: "2016-07"' in after.splitlines()
    assert not [line for line in _changed_lines(text, after) if "badge" in line]


@pytest.mark.parametrize("change", ["reorder", "delete"])
def test_badge_travels_with_its_education_item(profile_data: dict[str, Any], change: str) -> None:
    profile_data["education"] = [
        {"institution": "First", "degree": "BSc", "date": "2012-07", "badge": "first.png"},
        {"institution": "Second", "degree": "MSc", "date": "2015-07", "badge": "second.png"},
    ]
    profile = Profile.model_validate(profile_data)
    payload = EditableProfile.from_profile(profile).model_dump()
    if change == "reorder":
        payload["education"].reverse()
    else:
        del payload["education"][0]

    text = dump_yaml(load_yaml_text(profile.model_dump_json()))
    prepared = prepare_edit(load_yaml_text(text), profile, EditableProfile.model_validate(payload))

    badges = {item.institution: item.badge for item in prepared.profile.education}
    assert badges["Second"] == "second.png"
    assert badges.get("First", "first.png") == "first.png"


def test_diff_lists_every_field_a_restore_can_change(profile_data: dict[str, Any]) -> None:
    current = Profile.model_validate(profile_data)
    other = current.model_copy(deep=True)
    other.identity.name = "Someone Else (synthetic)"
    other.identity.photo = "other.png"
    other.identity.contacts.phone = "+39 000 1234567"
    other.education[0].badge = "other-badge.png"

    paths = {change.path for change in diff_profiles(current, other)}

    assert {
        "identity.name",
        "identity.photo",
        "identity.contacts.phone",
        "education[0].badge",
    } <= paths


def test_duplicate_key_error_does_not_echo_values(tmp_path: Path) -> None:
    path = tmp_path / "duplicate.yaml"
    path.write_text("phone: SECRET-ONE\nphone: SECRET-TWO\n", encoding="utf-8")

    with pytest.raises(ProfileError) as info:
        load_profile(path)

    assert "duplicate key" in str(info.value)
    assert "SECRET" not in str(info.value)


def test_control_character_is_a_profile_error(tmp_path: Path) -> None:
    path = tmp_path / "control.yaml"
    path.write_bytes(b"summary: bad \x07 byte\n")

    with pytest.raises(ProfileError, match="not valid YAML"):
        load_profile(path)


@pytest.fixture
def crlf_profile(tmp_path: Path, profile_data: dict[str, Any]) -> Path:
    profile_data["metadata"] = {"synthetic": False, "public": False, "version": 2}
    body = dump_yaml(load_yaml_text(Profile.model_validate(profile_data).model_dump_json()))
    path = tmp_path / "candidate.private.yaml"
    path.write_bytes(f"# a comment\n{body}".replace("\n", "\r\n").encode("utf-8"))
    return path


def test_restore_of_a_crlf_snapshot_does_not_double_carriage_returns(crlf_profile: Path) -> None:
    store = ProfileStore.load(crlf_profile)
    history = History(crlf_profile)
    snapshot = history.snapshot(crlf_profile.read_bytes(), store.current.version)

    prepared = prepare_restore(history, store.current.profile, snapshot.id).prepared

    assert "\r" not in dump_yaml(prepared.tree)


def _new_summary(path: Path) -> Prepared:
    text = path.read_text(encoding="utf-8")
    return _prepared(text, lambda payload: payload.update(summary="A new summary."))


async def test_failed_prune_does_not_fail_a_saved_edit(
    crlf_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ProfileStore.load(crlf_profile)
    history = History(crlf_profile)

    def locked(_keep: int) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(history, "prune", locked)
    prepared = _new_summary(crlf_profile)

    version = await ProfileWriter(store, history, keep=30).save(prepared, store.current.version)

    assert version == store.current.version
    assert store.current.profile.summary == "A new summary."


async def test_failed_snapshot_is_a_write_error(
    crlf_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ProfileStore.load(crlf_profile)
    history = History(crlf_profile)
    version = store.current.version

    def locked(_data: bytes, _version: str) -> Path:
        raise PermissionError("locked")

    monkeypatch.setattr(history, "snapshot", locked)
    prepared = _new_summary(crlf_profile)

    with pytest.raises(ProfileWriteError):
        await ProfileWriter(store, history, keep=30).save(prepared, store.current.version)

    assert file_version(_read(crlf_profile)) == version


@pytest.mark.parametrize("value", ["a\nb", "a\n\nb", "a\n  b", "a\n- b", "a b \nc", "trailing "])
@pytest.mark.parametrize("field", ["summary", "description"])
def test_multiline_edit_of_a_folded_field_is_kept_exactly(field: str, value: str) -> None:
    text = SYNTHETIC.read_text(encoding="utf-8")

    def edit(payload: dict[str, Any]) -> None:
        target = payload if field == "summary" else payload["experience"][0]
        target[field] = value

    prepared = _prepared(text, edit)  # raises MergeError if the merge does not keep the value

    result = _profile_of(dump_yaml(prepared.tree))
    written = result.summary if field == "summary" else result.experience[0].description
    assert written == value
