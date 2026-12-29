from typing import Any

import pytest
from pydantic import ValidationError

from app.profile.schema import Profile, check_summary


def _error_text(data: dict[str, Any]) -> str:
    with pytest.raises(ValidationError) as info:
        Profile.model_validate(data)
    return str(info.value)


def test_valid_profile_parses(profile_data: dict[str, Any]) -> None:
    profile = Profile.model_validate(profile_data)
    assert profile.identity.name.startswith("Alex")
    assert profile.metadata.version == 2


def test_duplicate_id_is_named(profile_data: dict[str, Any]) -> None:
    profile_data["projects"].append({**profile_data["projects"][0], "details": []})
    assert "duplicate ids: proj-1" in _error_text(profile_data)


def test_duplicate_detail_id_is_named(profile_data: dict[str, Any]) -> None:
    entry = profile_data["experience"][0]
    duplicate = entry["details"][0]["id"]
    entry["details"].append({"id": duplicate, "text": "again"})
    assert f"duplicate ids: {duplicate}" in _error_text(profile_data)


def test_detail_id_must_use_parent_prefix(profile_data: dict[str, Any]) -> None:
    profile_data["experience"][0]["details"][0]["id"] = "proj-2.d1"
    assert "proj-2.d1" in _error_text(profile_data)


def test_detail_with_unknown_parent_is_named(profile_data: dict[str, Any]) -> None:
    profile_data["experience"][0]["details"][0]["id"] = "exp-999.d1"
    assert "exp-999.d1" in _error_text(profile_data)


@pytest.mark.parametrize("bad", ["Exp_1", "exp--1", "-exp", "exp 1", ""])
def test_invalid_id_format_rejected(profile_data: dict[str, Any], bad: str) -> None:
    profile_data["experience"][0]["id"] = bad
    profile_data["experience"][0]["details"] = []
    assert "experience.0.id" in _error_text(profile_data)


def test_v1_fields_rejected(profile_data: dict[str, Any]) -> None:
    profile_data["candidate"] = {"name": "x"}
    profile_data["achievements"] = []
    text = _error_text(profile_data)
    assert "candidate" in text
    assert "achievements" in text


def test_start_after_end_names_experience(profile_data: dict[str, Any]) -> None:
    profile_data["experience"][0].update(start="2024-05", end="2023-01")
    assert "experience exp-1 starts after it ends" in _error_text(profile_data)


def test_end_none_means_present(profile_data: dict[str, Any]) -> None:
    assert Profile.model_validate(profile_data).experience[0].end is None


@pytest.mark.parametrize("bad", ["2024-13", "2024-1", "2024", "24-01"])
def test_invalid_year_month_rejected(profile_data: dict[str, Any], bad: str) -> None:
    profile_data["education"][0]["date"] = bad
    assert "education.0.date" in _error_text(profile_data)


def test_headline_must_be_an_option(profile_data: dict[str, Any]) -> None:
    profile_data["identity"]["headline"] = "Chief Wizard"
    assert "headline" in _error_text(profile_data)


def test_summary_90_words_accepted() -> None:
    assert check_summary(" ".join(["w"] * 90))


def test_summary_91_words_rejected(profile_data: dict[str, Any]) -> None:
    profile_data["summary"] = " ".join(["w"] * 91)
    text = _error_text(profile_data)
    assert "summary" in text
    assert "91 words" in text


def test_summary_651_chars_rejected(profile_data: dict[str, Any]) -> None:
    profile_data["summary"] = " ".join(["abcdefghi"] * 70)[:651]
    assert len(profile_data["summary"].split()) <= 90
    assert "651 characters" in _error_text(profile_data)


@pytest.mark.parametrize(
    "bad", ["javascript:alert(1)", "data:text/html,x", "ftp://x.org", "https://"]
)
def test_javascript_url_rejected(profile_data: dict[str, Any], bad: str) -> None:
    profile_data["identity"]["contacts"]["github"] = bad
    assert "github" in _error_text(profile_data)


def test_linkedin_url_must_be_http(profile_data: dict[str, Any]) -> None:
    profile_data["identity"]["contacts"]["linkedin"]["url"] = "javascript:alert(1)"
    assert "linkedin" in _error_text(profile_data)


def test_invalid_email_and_phone_rejected(profile_data: dict[str, Any]) -> None:
    profile_data["identity"]["contacts"]["email"] = "not-an-email"
    assert "email" in _error_text(profile_data)
    profile_data["identity"]["contacts"]["email"] = "a@example.com"
    profile_data["identity"]["contacts"]["phone"] = "call me"
    assert "phone" in _error_text(profile_data)


def test_language_default_and_validation(profile_data: dict[str, Any]) -> None:
    del profile_data["language"]
    assert Profile.model_validate(profile_data).language == "en"
    profile_data["language"] = "<script>"
    assert "language" in _error_text(profile_data)


def test_public_links_are_linkedin_and_github(profile_data: dict[str, Any]) -> None:
    links = Profile.model_validate(profile_data).public_links()
    assert [(link.label, link.url) for link in links] == [
        ("LinkedIn: Alex", "https://www.linkedin.com/in/alex"),
        ("GitHub", "https://github.com/alex"),
    ]


def test_public_links_empty_without_contacts(profile_data: dict[str, Any]) -> None:
    profile_data["identity"]["contacts"] = {}
    assert Profile.model_validate(profile_data).public_links() == []


def _public(profile_data: dict[str, Any]) -> dict[str, Any]:
    profile_data["metadata"] = {"public": True, "version": 2}
    for field in ("phone", "email", "location"):
        profile_data["identity"]["contacts"].pop(field)
    return profile_data


def test_public_profile_without_contacts_is_valid(profile_data: dict[str, Any]) -> None:
    profile = Profile.model_validate(_public(profile_data))
    assert profile.metadata.public is True
    assert profile.metadata.synthetic is False


def _rejects_contact_field(profile_data: dict[str, Any], field: str) -> None:
    profile_data = _public(profile_data)
    profile_data["identity"]["contacts"][field] = {
        "phone": "+1 555 0100",
        "email": "alex@example.com",
        "location": "Remote",
    }[field]
    assert f"identity.contacts.{field}" in _error_text(profile_data)


def test_public_profile_rejects_phone(profile_data: dict[str, Any]) -> None:
    _rejects_contact_field(profile_data, "phone")


def test_public_profile_rejects_email(profile_data: dict[str, Any]) -> None:
    _rejects_contact_field(profile_data, "email")


def test_public_profile_rejects_location(profile_data: dict[str, Any]) -> None:
    _rejects_contact_field(profile_data, "location")


def test_public_and_synthetic_rejected(profile_data: dict[str, Any]) -> None:
    profile_data["metadata"] = {"public": True, "synthetic": True, "version": 2}
    assert "metadata" in _error_text(profile_data)


def test_retired_ids_default_empty(profile_data: dict[str, Any]) -> None:
    assert Profile.model_validate(profile_data).metadata.retired_ids == []


def test_live_id_in_retired_is_rejected(profile_data: dict[str, Any]) -> None:
    profile_data["metadata"]["retired_ids"] = ["proj-1"]
    assert "proj-1" in _error_text(profile_data)


def test_live_detail_id_in_retired_is_rejected(profile_data: dict[str, Any]) -> None:
    profile_data["metadata"]["retired_ids"] = ["exp-1.d1"]
    assert "exp-1.d1" in _error_text(profile_data)


def test_retired_ids_of_deleted_items_are_accepted(profile_data: dict[str, Any]) -> None:
    profile_data["metadata"]["retired_ids"] = ["proj-old", "proj-old.d1"]
    profile = Profile.model_validate(profile_data)
    assert profile.metadata.retired_ids == ["proj-old", "proj-old.d1"]


def test_older_profile_without_field_loads(profile_data: dict[str, Any]) -> None:
    assert "retired_ids" not in profile_data["metadata"]
    assert Profile.model_validate(profile_data).metadata.version == 2
