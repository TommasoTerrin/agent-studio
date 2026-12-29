"""Tests for the editable draft models and `prepare_edit` (design decisions 4 and 5)."""

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from app.profile.editing.models import (
    EditableProfile,
    EditError,
    NewId,
    Problem,
    prepare_edit,
)
from app.profile.schema import Profile
from app.profile.yaml_io import dump_yaml, load_yaml_text


@pytest.fixture
def profile() -> Profile:
    return _profile()


def _draft(profile: Profile) -> dict[str, Any]:
    """The payload the editor sends for an unchanged profile."""
    return EditableProfile.from_profile(profile).model_dump()


def _tree(profile: Profile) -> object:
    """A round-trip YAML tree of the profile, as the loader would build it from the file."""
    return load_yaml_text(dump_yaml(profile.model_dump(mode="json")))


def _loc(problems: list[Problem]) -> list[tuple[Any, ...]]:
    return [problem.loc for problem in problems]


def test_unchanged_draft_reproduces_the_profile(profile: Profile) -> None:
    prepared = prepare_edit(
        _tree(profile), profile, EditableProfile.model_validate(_draft(profile))
    )
    assert prepared.profile == profile
    assert prepared.new_ids == []
    assert prepared.retired_ids == profile.metadata.retired_ids


def test_reorder_keeps_ids(profile: Profile) -> None:
    payload = _draft(profile)
    payload["experience"].append(
        {
            "id": None,
            "kind": "job",
            "org": "Beta",
            "role": "Lead",
            "start": "2021-01",
            "end": None,
            "description": "Led.",
            "details": [],
        }
    )
    first = prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    assert len(first.profile.experience) == 2
    # Saving a reordered draft keeps every id: the order changes, the ids do not.
    payload = EditableProfile.from_profile(first.profile).model_dump()
    payload["experience"].insert(0, payload["experience"].pop())
    moved = prepare_edit(
        _tree(first.profile), first.profile, EditableProfile.model_validate(payload)
    )
    first_ids = [item.id for item in first.profile.experience]
    moved_ids = [item.id for item in moved.profile.experience]
    assert moved_ids == [first_ids[1], first_ids[0]]
    assert moved.profile.experience[0].org == "Beta"
    assert moved.new_ids == []


def test_unknown_id_is_rejected(profile: Profile) -> None:
    payload = _draft(profile)
    payload["experience"][0]["id"] = "exp-999"
    with pytest.raises(EditError) as exc:
        prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    assert ("experience", 0, "id") in _loc(exc.value.problems)
    assert "exp-999" in exc.value.problems[0].msg


def test_detail_of_another_parent_is_rejected(profile: Profile) -> None:
    payload = _draft(profile)
    payload["experience"][0]["details"][0]["id"] = "proj-agent.d1"
    with pytest.raises(EditError) as exc:
        prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    assert ("experience", 0, "details", 0, "id") in _loc(exc.value.problems)


def test_new_items_get_ids(profile: Profile) -> None:
    payload = _draft(profile)
    payload["experience"].append(
        {
            "id": None,
            "kind": "job",
            "org": "Globex",
            "role": "Senior Engineer",
            "start": "2021-01",
            "end": None,
            "description": "Built things.",
            "details": [{"id": None, "text": "Shipped faster."}],
        }
    )
    payload["projects"].append(
        {
            "id": None,
            "group": "software_oss",
            "name": "CLI Tool",
            "description": "A tool.",
            "url": None,
            "details": [],
        }
    )
    payload["skill_groups"].append(
        {"id": None, "label": "Data", "items": ["SQL"], "note": None, "details": []}
    )
    prepared = prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    ids = [item.id for item in prepared.profile.experience]
    assert ids == ["exp-1", "exp-globex-senior-engineer"]
    assert prepared.profile.experience[1].details[0].id == "exp-globex-senior-engineer.d1"
    assert prepared.profile.projects[-1].id == "proj-cli-tool"
    assert prepared.profile.skill_groups[-1].id == "skill-data"
    assert prepared.new_ids == [
        NewId(path="experience.1", id="exp-globex-senior-engineer"),
        NewId(path="experience.1.details.0", id="exp-globex-senior-engineer.d1"),
        NewId(path="projects.1", id="proj-cli-tool"),
        NewId(path="skill_groups.1", id="skill-data"),
    ]


def test_new_detail_after_deletion_gets_next_number(profile: Profile) -> None:
    payload = _draft(profile)
    # proj-agent has d1; add d2, delete d1, then save and add another detail.
    payload["projects"][0]["details"] = [
        {"id": "proj-agent.d1", "text": "Used evals."},
        {"id": None, "text": "Added logging."},
    ]
    first = prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    assert [d.id for d in first.profile.projects[0].details] == ["proj-agent.d1", "proj-agent.d2"]

    payload = EditableProfile.from_profile(first.profile).model_dump()
    payload["projects"][0]["details"] = [{"id": "proj-agent.d2", "text": "Added logging."}]
    second = prepare_edit(
        _tree(first.profile), first.profile, EditableProfile.model_validate(payload)
    )
    assert second.profile.projects[0].details[0].id == "proj-agent.d2"
    assert "proj-agent.d1" in second.profile.metadata.retired_ids

    payload = EditableProfile.from_profile(second.profile).model_dump()
    payload["projects"][0]["details"].append({"id": None, "text": "Fresh."})
    third = prepare_edit(
        _tree(second.profile), second.profile, EditableProfile.model_validate(payload)
    )
    assert third.profile.projects[0].details[-1].id == "proj-agent.d3"


def test_deleted_items_and_details_are_retired(profile: Profile) -> None:
    payload = _draft(profile)
    payload["projects"][0]["details"] = [{"id": None, "text": "New one."}]
    payload["experience"] = []
    prepared = prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    assert prepared.profile.experience == []
    retired = prepared.profile.metadata.retired_ids
    assert "proj-agent.d1" in retired
    assert "proj-agent" not in retired
    assert "exp-1" in retired
    assert "exp-1.d1" in retired


def test_deleted_project_id_is_not_reused(profile: Profile) -> None:
    payload = _draft(profile)
    payload["projects"] = []
    deleted = prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    payload = _draft(deleted.profile)
    payload["projects"].append(
        {
            "id": None,
            "group": "selected_ai",
            "name": "Agent",
            "description": "A new agent.",
            "url": None,
            "details": [],
        }
    )
    prepared = prepare_edit(
        _tree(deleted.profile), deleted.profile, EditableProfile.model_validate(payload)
    )
    assert prepared.profile.projects[0].id == "proj-agent-2"


def test_headline_must_be_an_option(profile: Profile) -> None:
    payload = _draft(profile)
    payload["identity"]["headline"] = "Wizard"
    with pytest.raises(EditError) as exc:
        prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    messages = [problem.msg for problem in exc.value.problems]
    assert any("identity.headline" in message for message in messages)
    # A cross-field schema error still points at the field the editor must mark.
    assert ("identity", "headline") in [problem.loc for problem in exc.value.problems]


def test_headline_options_must_be_unique(profile: Profile) -> None:
    payload = _draft(profile)
    payload["headline_options"] = ["Backend Engineer", "Backend Engineer"]
    with pytest.raises(EditError):
        prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))


def test_limits_use_the_schema(profile: Profile) -> None:
    payload = _draft(profile)
    item = payload["experience"][0]
    payload_over = copy.deepcopy(payload)
    payload_over["experience"] = [copy.deepcopy(item) for _ in range(13)]
    with pytest.raises(ValidationError):
        EditableProfile.model_validate(payload_over)

    payload_over = copy.deepcopy(payload)
    payload_over["experience"][0]["details"] = [{"id": None, "text": "detail"} for _ in range(11)]
    with pytest.raises(ValidationError):
        EditableProfile.model_validate(payload_over)

    payload_over = copy.deepcopy(payload)
    payload_over["summary"] = " ".join(["word"] * 91)
    with pytest.raises(ValidationError):
        EditableProfile.model_validate(payload_over)


def test_non_editable_fields_rejected(profile: Profile) -> None:
    payload = _draft(profile)
    payload["identity"]["contacts"] = {"email": "other@example.com"}
    with pytest.raises(ValidationError):
        EditableProfile.model_validate(payload)

    payload = _draft(profile)
    payload["identity"]["photo"] = "photos/me.png"
    with pytest.raises(ValidationError):
        EditableProfile.model_validate(payload)

    payload = _draft(profile)
    payload["metadata"] = {"version": 2}
    with pytest.raises(ValidationError):
        EditableProfile.model_validate(payload)

    payload = _draft(profile)
    payload["language"] = "it"
    with pytest.raises(ValidationError):
        EditableProfile.model_validate(payload)


def test_public_profile_rules_still_apply(profile: Profile) -> None:
    payload = _draft(profile)
    payload["identity"]["headline"] = "Wizard"
    public = profile.model_copy(
        update={
            "metadata": profile.metadata.model_copy(update={"public": True, "synthetic": False}),
            "identity": profile.identity.model_copy(
                update={
                    "contacts": profile.identity.contacts.model_copy(
                        update={"phone": None, "email": None, "location": None}
                    )
                }
            ),
        }
    )
    with pytest.raises(EditError):
        prepare_edit(_tree(public), public, EditableProfile.model_validate(payload))
    ok = prepare_edit(_tree(public), public, EditableProfile.model_validate(_draft(public)))
    assert ok.profile.metadata.public


def test_restored_live_id_that_is_retired_is_rejected(profile: Profile) -> None:
    retired = profile.model_copy(
        update={"metadata": profile.metadata.model_copy(update={"retired_ids": ["proj-agent.d2"]})}
    )
    payload = _draft(retired)
    payload["projects"][0]["details"].append({"id": None, "text": "New."})
    prepared = prepare_edit(_tree(retired), retired, EditableProfile.model_validate(payload))
    # d2 is retired: the new detail gets d3, never d2.
    assert prepared.profile.projects[0].details[-1].id == "proj-agent.d3"


def test_education_keeps_its_badge(profile: Profile) -> None:
    payload = _draft(profile)
    payload["education"][0]["degree"] = "MSc"
    prepared = prepare_edit(_tree(profile), profile, EditableProfile.model_validate(payload))
    assert prepared.profile.education[0].degree == "MSc"
    assert prepared.profile.education[0].badge == "badges/uni.png"


def _profile() -> Profile:
    return Profile.model_validate(
        {
            "metadata": {"synthetic": True, "version": 2},
            "language": "en",
            "identity": {
                "name": "Alex Example (synthetic)",
                "headline": "Backend Engineer",
                "photo": None,
                "contacts": {
                    "phone": "+1 555 0100",
                    "email": "alex@example.com",
                    "linkedin": {"label": "LinkedIn: Alex", "url": "https://linkedin.com/in/alex"},
                    "github": "https://github.com/alex",
                    "location": "Remote",
                },
            },
            "summary": "A short summary of the fictional candidate.",
            "headline_options": ["Backend Engineer", "Platform Engineer"],
            "experience": [
                {
                    "id": "exp-1",
                    "kind": "job",
                    "org": "Acme",
                    "role": "Engineer",
                    "start": "2020-01",
                    "end": None,
                    "description": "Built services.",
                    "details": [{"id": "exp-1.d1", "text": "Cut latency by half."}],
                }
            ],
            "education": [
                {
                    "institution": "Uni",
                    "degree": "BSc",
                    "date": "2016-07",
                    "badge": "badges/uni.png",
                }
            ],
            "languages": [{"name": "English", "level": "C1"}],
            "skill_groups": [{"id": "skill-backend", "label": "Backend", "items": ["Python"]}],
            "projects": [
                {
                    "id": "proj-agent",
                    "group": "selected_ai",
                    "name": "Agent",
                    "description": "An agent.",
                    "details": [{"id": "proj-agent.d1", "text": "Used evals."}],
                }
            ],
            "practices": {"title": "Workflow", "items": ["Small PRs"]},
        }
    )
