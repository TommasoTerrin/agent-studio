from pathlib import Path

import pytest

from app.agents.screening.schemas import GroundedRequirement
from app.agents.screening.tailoring.grounding import check_proposal
from app.agents.screening.tailoring.offline import make_test_proposal
from app.agents.screening.tailoring.prompt import build_tailor_prompt
from app.agents.screening.tailoring.schemas import summary_text
from app.profile import EvidenceIndex, Profile, load_profile

pytestmark = pytest.mark.unit

FICTIONAL_POSTING = (
    "Senior Python Engineer (fictional). Build FastAPI services and LLM features for agents. "
    "Docker and Kubernetes tooling a plus. Fully remote."
)


def profile_for(name: str) -> Profile:
    if name == "synthetic":
        return load_profile("profiles/example.synthetic.yaml")
    paths = sorted(Path("profiles").glob("*.public.yaml"))
    assert paths, "no committed public profile"
    return load_profile(paths[0])


def requirement(
    text: str,
    status: str,
    evidence_ids: list[str],
    priority: str = "must_have",
) -> GroundedRequirement:
    return GroundedRequirement(
        requirement=text,
        priority=priority,  # pyright: ignore[reportArgumentType]
        status=status,  # pyright: ignore[reportArgumentType]
        original_status=status,  # pyright: ignore[reportArgumentType]
        evidence_ids=evidence_ids,
        dropped_ids=[],
        unverified=False,
        explanation="Grounded by code.",
    )


def fictional_requirements(index: EvidenceIndex) -> list[GroundedRequirement]:
    ids = list(index)
    first, second = ids[0], ids[1] if len(ids) > 1 else ids[0]
    return [
        requirement("Python services in production", "met", [first, second]),
        requirement("Kubernetes operations", "missing", []),
        requirement("Docker tooling", "partial", [first], priority="nice_to_have"),
    ]


@pytest.mark.parametrize("name", ["synthetic", "public"])
def test_offline_proposal_passes_all_checks(name: str) -> None:
    profile = profile_for(name)
    index = EvidenceIndex.from_profile(profile)
    requirements = fictional_requirements(index)
    prompt = build_tailor_prompt(profile, "Remote preferred.", FICTIONAL_POSTING, requirements)

    output = make_test_proposal(profile, index, prompt)

    problems = check_proposal(output, index, len(requirements), profile.headline_options)
    assert problems.hard == []
    assert problems.soft == []
    summary = summary_text(output)
    assert 60 <= len(summary.split()) <= 90
    assert len(summary) <= 650


def test_offline_proposal_is_deterministic() -> None:
    profile = profile_for("synthetic")
    index = EvidenceIndex.from_profile(profile)
    requirements = fictional_requirements(index)
    prompt = build_tailor_prompt(profile, "Remote preferred.", FICTIONAL_POSTING, requirements)

    first = make_test_proposal(profile, index, prompt)
    second = make_test_proposal(profile, index, prompt)

    assert first == second


def test_offline_headline_is_an_option() -> None:
    profile = profile_for("synthetic")
    index = EvidenceIndex.from_profile(profile)
    requirements = fictional_requirements(index)
    prompt = build_tailor_prompt(profile, "", FICTIONAL_POSTING, requirements)

    output = make_test_proposal(profile, index, prompt)

    assert output.headline in profile.headline_options
    # The synthetic options mention AI/Backend; the posting is about Python/LLM.
    assert output.headline == profile.headline_options[0]


def test_offline_uses_met_evidence_first() -> None:
    profile = profile_for("synthetic")
    index = EvidenceIndex.from_profile(profile)
    requirements = [
        requirement("Python services in production", "met", ["skill-backend"]),
        requirement("Kubernetes operations", "missing", []),
    ]
    prompt = build_tailor_prompt(profile, "", FICTIONAL_POSTING, requirements)

    output = make_test_proposal(profile, index, prompt)

    assert output.sentences[0].evidence_ids == ["skill-backend"]
    assert output.sentences[0].requirement_refs == [1]
    assert len(output.sentences) >= 2
