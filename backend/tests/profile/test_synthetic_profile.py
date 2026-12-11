from pathlib import Path

from app.profile import load_profile

PROFILES = Path(__file__).resolve().parents[2] / "profiles"
SYNTHETIC = PROFILES / "example.synthetic.yaml"


def test_synthetic_profile_fills_every_section() -> None:
    profile = load_profile(SYNTHETIC)
    assert profile.metadata.synthetic
    assert "(synthetic)" in profile.identity.name
    assert profile.identity.photo is None
    assert profile.summary
    assert len(profile.headline_options) >= 2
    assert profile.education
    assert profile.languages
    assert profile.skill_groups
    assert profile.practices is not None
    assert profile.practices.items
    assert profile.identity.contacts.phone == "+1 555 0100"
    assert (profile.identity.contacts.email or "").endswith("@example.com")
    kinds = [e.kind for e in profile.experience]
    assert kinds.count("job") == 3
    assert kinds.count("research_collaboration") == 1
    groups = [p.group for p in profile.projects]
    assert groups.count("selected_ai") == 2
    assert groups.count("software_oss") == 3
    assert all(e.details for e in profile.experience)


def test_template_profile_is_valid() -> None:
    profile = load_profile(PROFILES / "TEMPLATE.yaml")
    assert profile.metadata.version == 2
    assert not profile.metadata.synthetic
