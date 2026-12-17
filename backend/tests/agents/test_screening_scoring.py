from typing import Literal

from app.agents.screening.inputs import Posting
from app.agents.screening.schemas import (
    GroundedPosting,
    GroundedRequirement,
    KeywordCoverage,
    PostingAnalysis,
    RequirementAssessment,
)
from app.agents.screening.scoring import counts, display_name, ground_posting, rank, score
from app.profile import EvidenceIndex, Profile

PRIORITY = Literal["must_have", "nice_to_have"]
STATUS = Literal["met", "partial", "missing"]


def _profile() -> Profile:
    return Profile.model_validate(
        {
            "metadata": {"synthetic": True, "version": 2},
            "language": "en",
            "identity": {"name": "Alex Example", "headline": "Backend Engineer"},
            "summary": "Backend engineer.",
            "headline_options": ["Backend Engineer"],
            "experience": [
                {
                    "id": "exp-1",
                    "org": "Acme",
                    "role": "Engineer",
                    "start": "2020-01",
                    "description": "Built services.",
                }
            ],
            "education": [],
            "languages": [],
            "skill_groups": [{"id": "skill-backend", "label": "Backend", "items": ["Python"]}],
            "projects": [],
            "practices": {"title": "Workflow", "items": ["Small PRs"]},
        }
    )


def _assessment(
    requirement: str = "Python",
    priority: PRIORITY = "must_have",
    status: STATUS = "met",
    evidence_ids: list[str] | None = None,
) -> RequirementAssessment:
    return RequirementAssessment(
        requirement=requirement,
        priority=priority,
        status=status,
        evidence_ids=["exp-1"] if evidence_ids is None else evidence_ids,
        explanation="Used at Acme.",
    )


def _analysis(*requirements: RequirementAssessment) -> PostingAnalysis:
    return PostingAnalysis(
        role_title="Engineer",
        company="Acme",
        summary="Needs a backend engineer.",
        requirements=list(requirements),
    )


def _posting(text: str = "x" * 60, label: str = "") -> Posting:
    return Posting(text=text, label=label)


def _grounded(
    index: int,
    posting_score: int,
    missing: tuple[str, ...] = (),
    must_have_met: int = 0,
) -> GroundedPosting:
    return GroundedPosting(
        index=index,
        name=f"Posting {index}",
        summary="A posting.",
        requirements=[],
        score=posting_score,
        must_have_met=must_have_met,
        must_have_total=max(must_have_met, len(missing)),
        missing_must_haves=list(missing),
        keywords=KeywordCoverage(covered=[], missing=[], percent=None),
    )


def _requirement(
    priority: PRIORITY = "must_have",
    status: STATUS = "met",
    requirement: str = "Python",
) -> GroundedRequirement:
    return GroundedRequirement(
        requirement=requirement,
        priority=priority,
        status=status,
        original_status=status,
        evidence_ids=["exp-1"],
        dropped_ids=[],
        unverified=False,
        explanation="Used at Acme.",
    )


def test_worked_example_score_50() -> None:
    requirements = [
        _requirement("must_have", "met", "A"),
        _requirement("must_have", "partial", "B"),
        _requirement("must_have", "missing", "C"),
        _requirement("nice_to_have", "met", "D"),
        _requirement("nice_to_have", "missing", "E"),
    ]
    assert score(requirements) == 50
    assert counts(requirements) == (1, 3, ["C"])


def test_all_met_is_100() -> None:
    requirements = [_requirement("must_have", "met"), _requirement("nice_to_have", "met")]
    assert score(requirements) == 100


def test_all_missing_is_0() -> None:
    assert score([_requirement("must_have", "missing")]) == 0


def test_round_half_up() -> None:
    requirements = [_requirement("must_have", "met"), _requirement("nice_to_have", "partial")]
    assert score(requirements) == 88


def test_unknown_ids_dropped_and_recorded() -> None:
    profile = _profile()
    grounded = ground_posting(
        1,
        _posting(),
        _analysis(_assessment(evidence_ids=["exp-1", "exp-999"])),
        EvidenceIndex.from_profile(profile),
        profile,
    )
    requirement = grounded.requirements[0]
    assert requirement.status == "met"
    assert requirement.evidence_ids == ["exp-1"]
    assert requirement.dropped_ids == ["exp-999"]
    assert requirement.unverified is False


def test_met_without_valid_evidence_becomes_missing_unverified() -> None:
    profile = _profile()
    grounded = ground_posting(
        1,
        _posting(),
        _analysis(_assessment(evidence_ids=["exp-999"])),
        EvidenceIndex.from_profile(profile),
        profile,
    )
    requirement = grounded.requirements[0]
    assert requirement.status == "missing"
    assert requirement.original_status == "met"
    assert requirement.unverified is True
    assert requirement.evidence_ids == []
    assert requirement.dropped_ids == ["exp-999"]


def test_missing_without_evidence_is_not_flagged() -> None:
    profile = _profile()
    grounded = ground_posting(
        1,
        _posting(),
        _analysis(_assessment(status="missing", evidence_ids=[])),
        EvidenceIndex.from_profile(profile),
        profile,
    )
    assert grounded.requirements[0].unverified is False


def test_duplicate_ids_deduplicated() -> None:
    profile = _profile()
    grounded = ground_posting(
        1,
        _posting(),
        _analysis(_assessment(evidence_ids=["exp-1", "exp-1"])),
        EvidenceIndex.from_profile(profile),
        profile,
    )
    assert grounded.requirements[0].evidence_ids == ["exp-1"]


def test_missing_must_haves_listed_but_score_not_zero() -> None:
    profile = _profile()
    grounded = ground_posting(
        1,
        _posting(),
        _analysis(
            _assessment("A", "must_have", "met"),
            _assessment("B", "must_have", "missing", evidence_ids=[]),
        ),
        EvidenceIndex.from_profile(profile),
        profile,
    )
    assert grounded.must_have_met == 1
    assert grounded.must_have_total == 2
    assert grounded.missing_must_haves == ["B"]
    assert grounded.score > 0


def test_rank_by_score_then_missing_must_haves_then_input_order() -> None:
    ranked = rank(
        [
            _grounded(1, 90),
            _grounded(2, 80, missing=("SQL",)),
            _grounded(3, 80),
            _grounded(4, 80),
        ]
    )
    assert [posting.index for posting in ranked] == [1, 3, 4, 2]
    assert [posting.rank for posting in ranked] == [1, 2, 3, 4]


def test_display_name_fallbacks() -> None:
    analysis = _analysis(_assessment())
    assert display_name(2, _posting(label="My label"), analysis) == "My label"
    assert display_name(2, _posting(), analysis) == "Engineer at Acme"
    role_only = PostingAnalysis(role_title="Engineer", summary="S", requirements=[_assessment()])
    assert display_name(2, _posting(), role_only) == "Engineer"
    no_name = PostingAnalysis(summary="S", requirements=[_assessment()])
    assert display_name(2, _posting(), no_name) == "Posting 2"
