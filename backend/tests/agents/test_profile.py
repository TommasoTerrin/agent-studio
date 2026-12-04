from pathlib import Path

import pytest

from app.agents.prospect.profile import (
    CandidateProfile,
    EvidenceIndex,
    ProfileError,
    load_profile,
)

VALID = """
metadata: {synthetic: true}
candidate:
  name: Alex Example (synthetic)
  headline: Backend engineer
  location: Remote
  summary: Builds things.
  links: [{label: Site, url: "https://example.com"}]
skills:
  - {name: Python, evidence: [exp-1, ach-1]}
experiences:
  - {id: exp-1, company: Acme, role: Engineer, start: "2020-01", end: "2023-01", summary: Did work.}
projects:
  - {id: proj-1, name: Tool, description: A tool.}
achievements:
  - {id: ach-1, text: Cut latency, experience_id: exp-1}
education:
  - {id: edu-1, institution: Uni, degree: BSc}
certifications:
  - {id: cert-1, name: Cert, issuer: Org}
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "profile.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_valid_profile_loads_and_index_resolves_every_id(tmp_path: Path) -> None:
    profile = load_profile(write(tmp_path, VALID))
    assert isinstance(profile, CandidateProfile)
    assert profile.metadata.synthetic is True
    index = EvidenceIndex.from_profile(profile)
    for item_id, kind in [
        ("exp-1", "experience"),
        ("proj-1", "project"),
        ("ach-1", "achievement"),
        ("edu-1", "education"),
        ("cert-1", "certification"),
    ]:
        assert index[item_id].kind == kind
        assert index[item_id].label
    assert index["ach-1"].label == "Cut latency"
    assert "exp-999" not in index


def test_dangling_evidence_reference_names_the_id(tmp_path: Path) -> None:
    text = VALID.replace("[exp-1, ach-1]", "[exp-999]")
    with pytest.raises(ProfileError, match="exp-999"):
        load_profile(write(tmp_path, text))


def test_dangling_achievement_experience_names_the_id(tmp_path: Path) -> None:
    text = VALID.replace("experience_id: exp-1", "experience_id: exp-404")
    with pytest.raises(ProfileError, match="exp-404"):
        load_profile(write(tmp_path, text))


def test_duplicate_id_names_the_id(tmp_path: Path) -> None:
    text = VALID.replace("achievements:\n", "achievements:\n  - {id: ach-1, text: Other}\n")
    with pytest.raises(ProfileError, match="ach-1"):
        load_profile(write(tmp_path, text))


def test_id_shared_across_kinds_is_duplicate(tmp_path: Path) -> None:
    text = VALID.replace("id: proj-1", "id: exp-1")
    with pytest.raises(ProfileError, match="exp-1"):
        load_profile(write(tmp_path, text))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ProfileError, match="not found"):
        load_profile(tmp_path / "nope.yaml")


def test_invalid_yaml(tmp_path: Path) -> None:
    with pytest.raises(ProfileError, match="YAML"):
        load_profile(write(tmp_path, "a: [unclosed"))


def test_invalid_yaml_message_reports_position_not_profile_text(tmp_path: Path) -> None:
    text = VALID.replace(
        "summary: Builds things.", "summary: Negotiated secret deal\n   bad: [indent"
    )
    with pytest.raises(ProfileError, match="line") as exc:
        load_profile(write(tmp_path, text))
    assert "Negotiated" not in str(exc.value)
    assert "indent" not in str(exc.value)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "ftp://example.com"])
def test_link_with_unsafe_scheme_is_rejected(tmp_path: Path, url: str) -> None:
    text = VALID.replace('url: "https://example.com"', f'url: "{url}"')
    with pytest.raises(ProfileError, match="url"):
        load_profile(write(tmp_path, text))


def test_mailto_link_is_accepted(tmp_path: Path) -> None:
    text = VALID.replace('url: "https://example.com"', 'url: "mailto:alex@example.com"')
    assert load_profile(write(tmp_path, text)).candidate.links[0].url.startswith("mailto:")


def test_schema_violation_names_the_field(tmp_path: Path) -> None:
    text = VALID.replace("name: Alex Example (synthetic)\n", "")
    with pytest.raises(ProfileError, match="candidate"):
        load_profile(write(tmp_path, text))


def test_non_mapping_document(tmp_path: Path) -> None:
    with pytest.raises(ProfileError):
        load_profile(write(tmp_path, "- a\n- b\n"))


PROFILES = Path(__file__).resolve().parents[2] / "profiles"


@pytest.mark.parametrize("name", ["example.synthetic.yaml", "TEMPLATE.yaml"])
def test_committed_profiles_load_and_resolve_every_id(name: str) -> None:
    profile = load_profile(PROFILES / name)
    index = EvidenceIndex.from_profile(profile)
    assert len(index) == len(list(profile.items()))
    for skill in profile.skills:
        assert all(ref in index for ref in skill.evidence)


def test_synthetic_example_is_marked_synthetic() -> None:
    profile = load_profile(PROFILES / "example.synthetic.yaml")
    assert profile.metadata.synthetic is True
    assert "synthetic" in profile.candidate.name.lower()
