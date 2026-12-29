"""Tests for merging a draft into the round-trip YAML tree (`app.profile.editing.merge`)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from app.profile.editing import models
from app.profile.editing.models import EditableProfile, MergeError, Prepared, prepare_edit
from app.profile.schema import Profile
from app.profile.yaml_io import dump_yaml, has_unsupported_yaml, load_yaml_text, to_plain

PROFILES = Path(__file__).resolve().parents[2] / "profiles"
SYNTHETIC = PROFILES / "example.synthetic.yaml"

FIXTURE = """# top comment
metadata:
  synthetic: true
  version: 2

language: en

identity:
  name: Alex Example (synthetic)
  headline: Backend Engineer   # headline comment
  photo: null
  contacts:
    phone: null

summary: Old summary.   # summary comment

headline_options:
  - Backend Engineer
  - Platform Engineer

experience:
  - id: exp-a   # comment about a
    role: Engineer
    org: Acme
    kind: job
    start: "2020-01"
    end: null
    description: Built services.
    details:
      - id: exp-a.d1   # comment about a1
        text: Cut latency by half.
  - id: exp-b   # comment about b
    kind: job
    org: Beta
    role: Lead
    start: "2021-01"
    end: null
    description: Led the team.
    details: []

education: []
languages: []
skill_groups: []
projects: []
labels: {}
"""


def _profile_of(text: str) -> Profile:
    plain = to_plain(load_yaml_text(text))
    return Profile.model_validate(plain)


def _prepared(text: str, mutate: Callable[[dict[str, Any]], object]) -> Prepared:
    profile = _profile_of(text)
    payload: dict[str, Any] = EditableProfile.from_profile(profile).model_dump()
    mutate(payload)
    return prepare_edit(load_yaml_text(text), profile, EditableProfile.model_validate(payload))


def _plain_map(text: str) -> dict[str, Any]:
    plain = to_plain(load_yaml_text(text))
    if not isinstance(plain, dict):
        raise AssertionError("expected a YAML mapping")
    return cast("dict[str, Any]", plain)


def _without(text: str, key: str) -> dict[str, Any]:
    plain = _plain_map(text)
    plain.pop(key)
    return plain


def test_unchanged_draft_is_byte_identical() -> None:
    text = SYNTHETIC.read_text(encoding="utf-8")
    prepared = _prepared(text, lambda _payload: None)
    assert dump_yaml(prepared.tree) == text
    assert prepared.changes == []


def test_edit_summary_changes_only_that_text() -> None:
    text = SYNTHETIC.read_text(encoding="utf-8")
    prepared = _prepared(
        text, lambda payload: payload.update(summary="A brand new summary of the candidate.")
    )
    out = dump_yaml(prepared.tree)
    assert out != text
    assert _without(out, "summary") == _without(text, "summary")
    assert _profile_of(out).summary == "A brand new summary of the candidate."


def test_comments_and_key_order_survive() -> None:
    prepared = _prepared(
        FIXTURE, lambda payload: payload.update(summary="A new summary of the candidate.")
    )
    out = dump_yaml(prepared.tree)
    assert "# top comment" in out
    assert "# headline comment" in out
    assert "# comment about a" in out
    assert "# comment about a1" in out
    # The custom key order of the experience item is untouched.
    assert out.index("role: Engineer") < out.index("org: Acme") < out.index("kind: job")
    assert "summary: A new summary of the candidate." in out
    assert _profile_of(out).experience[0].org == "Acme"


def test_reorder_moves_comments_with_items() -> None:
    def swap(payload: dict[str, Any]) -> None:
        payload["experience"] = [payload["experience"][1], payload["experience"][0]]

    out = dump_yaml(_prepared(FIXTURE, swap).tree)
    assert out.index("# comment about b") < out.index("# comment about a")
    ids = [item.id for item in _profile_of(out).experience]
    assert ids == ["exp-b", "exp-a"]


def test_deleted_item_removes_its_comments_only() -> None:
    out = dump_yaml(_prepared(FIXTURE, lambda payload: payload["experience"].pop()).tree)
    assert "# comment about b" not in out
    assert "# comment about a" in out
    assert "# comment about a1" in out
    assert "# top comment" in out
    assert [item.id for item in _profile_of(out).experience] == ["exp-a"]


def test_new_item_appended_in_schema_field_order() -> None:
    def add(payload: dict[str, Any]) -> None:
        payload["experience"].append(
            {
                "id": None,
                "kind": "job",
                "org": "Globex",
                "role": "Engineer",
                "start": "2022-01",
                "end": None,
                "description": "Built new things.",
                "details": [{"id": None, "text": "Shipped the thing."}],
            }
        )
        payload["projects"].append(
            {
                "id": None,
                "group": "software_oss",
                "name": "Tool",
                "description": "A tool.",
                "url": None,
                "details": [],
            }
        )

    out = dump_yaml(_prepared(SYNTHETIC.read_text(encoding="utf-8"), add).tree)
    plain = _plain_map(out)
    experience = cast("list[dict[str, Any]]", plain["experience"])
    new_experience = experience[-1]
    new_detail = cast("dict[str, Any]", new_experience["details"][0])
    assert list(new_experience) == [
        "id",
        "kind",
        "org",
        "role",
        "start",
        "end",
        "description",
        "details",
    ]
    assert list(new_detail) == ["id", "text"]
    projects = cast("list[dict[str, Any]]", plain["projects"])
    assert list(projects[-1]) == ["id", "group", "name", "description", "url", "details"]


def test_positional_lists_update_in_place() -> None:
    def edit(payload: dict[str, Any]) -> None:
        payload["headline_options"][1] = "Data Engineer"
        payload["education"][0]["degree"] = "MSc in Computer Science (hons)"

    out = dump_yaml(_prepared(SYNTHETIC.read_text(encoding="utf-8"), edit).tree)
    plain = _profile_of(out)
    assert plain.headline_options == ["Backend & AI Engineer · Python Services", "Data Engineer"]
    assert plain.education[0].degree == "MSc in Computer Science (hons)"
    assert plain.education[0].badge is None
    assert plain.education[1].institution == "Example Technical College (fictional)"
    # The list order of the file is unchanged: education stays before languages.
    assert out.index("\neducation:") < out.index("\nlanguages:")


def test_merged_text_revalidates(monkeypatch: pytest.MonkeyPatch) -> None:
    text = SYNTHETIC.read_text(encoding="utf-8")
    prepared = _prepared(
        text, lambda payload: payload.update(summary="Rewritten summary for the check.")
    )
    out = dump_yaml(prepared.tree)
    assert Profile.model_validate(to_plain(load_yaml_text(out))) == prepared.profile

    def broken(tree: object, candidate: Profile) -> object:
        return tree

    monkeypatch.setattr(models, "merge_tree", broken)
    with pytest.raises(MergeError):
        _prepared(text, lambda payload: payload.update(summary="Rewritten summary for the check."))


def test_changes_list_has_one_entry_per_changed_field() -> None:
    prepared = _prepared(
        SYNTHETIC.read_text(encoding="utf-8"),
        lambda payload: (
            payload.update(summary="A different summary of the fictional candidate."),
            payload["experience"][0].update(description="A different description of the role."),
        ),
    )
    assert [(change.path, change.label) for change in prepared.changes] == [
        ("summary", "Summary"),
        ("experience[exp-3].description", "Fabrikam Labs (fictional) · AI Engineer — description"),
    ]
    summary_change = prepared.changes[0]
    assert summary_change.before is not None and summary_change.after is not None
    assert summary_change.after == "A different summary of the fictional candidate."
    description_change = prepared.changes[1]
    assert description_change.after == "A different description of the role."


def test_public_profile_merges_without_unsupported_yaml() -> None:
    # The merged text must stay editable: no anchors, aliases, flow mappings or extra documents.
    path = PROFILES / "tommaso-terrin.public.yaml"
    text = path.read_text(encoding="utf-8")
    prepared = _prepared(text, lambda payload: payload.update(summary="Public summary changed."))
    out = dump_yaml(prepared.tree)
    assert _profile_of(out).summary == "Public summary changed."
    assert not has_unsupported_yaml(load_yaml_text(out))
