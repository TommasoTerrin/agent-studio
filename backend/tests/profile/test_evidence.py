from typing import Any

from app.profile import EvidenceIndex, Profile


def _index(data: dict[str, Any]) -> EvidenceIndex:
    return EvidenceIndex.from_profile(Profile.model_validate(data))


def test_every_id_resolves_once(profile_data: dict[str, Any]) -> None:
    index = _index(profile_data)
    assert sorted(index) == ["exp-1", "exp-1.d1", "proj-1", "proj-1.d1", "skill-backend"]
    assert index["exp-1"].kind == "experience"
    assert index["exp-1"].label == "Engineer at Acme"
    assert index["proj-1"].kind == "project"
    assert index["skill-backend"].kind == "skill_group"
    assert index["skill-backend"].text == "Python"


def test_skill_group_text_includes_note(profile_data: dict[str, Any]) -> None:
    profile_data["skill_groups"][0].update(items=["Python", "Go"], note="Go is rusty")
    assert _index(profile_data)["skill-backend"].text == "Python, Go; Go is rusty"


def test_detail_label_includes_parent_and_text(profile_data: dict[str, Any]) -> None:
    item = _index(profile_data)["exp-1.d1"]
    assert item.kind == "detail"
    assert item.parent_id == "exp-1"
    assert item.label == "Engineer at Acme: Cut latency by half."
    assert item.text == "Cut latency by half."


def test_project_detail_resolves_with_parent(profile_data: dict[str, Any]) -> None:
    item = _index(profile_data)["proj-1.d1"]
    assert (item.kind, item.parent_id, item.label) == ("detail", "proj-1", "Agent: Used evals.")


def test_education_and_languages_are_not_evidence(profile_data: dict[str, Any]) -> None:
    kinds = {item.kind for item in _index(profile_data).values()}
    assert kinds <= {"experience", "project", "skill_group", "detail"}
    assert "Uni" not in " ".join(item.label for item in _index(profile_data).values())
