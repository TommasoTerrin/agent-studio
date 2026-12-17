import pytest
from pydantic import ValidationError

from app.agents.screening.schemas import (
    GroundedPosting,
    GroundedRequirement,
    KeywordCoverage,
)
from app.agents.screening.tailoring.grounding import check_proposal, ground_proposal
from app.agents.screening.tailoring.schemas import (
    ProposedSentence,
    TailorOutput,
    summary_text,
)
from app.profile import EvidenceIndex, load_profile

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
HEADLINES = PROFILE.headline_options
SOURCE_RUN_ID = "11111111-1111-1111-1111-111111111111"


def requirement(name: str, priority: str = "must_have", status: str = "met"):
    return GroundedRequirement(
        requirement=name,
        priority=priority,  # pyright: ignore[reportArgumentType]
        status=status,  # pyright: ignore[reportArgumentType]
        original_status=status,  # pyright: ignore[reportArgumentType]
        evidence_ids=["exp-1"],
        dropped_ids=[],
        unverified=False,
        explanation="Shown at Acme.",
    )


def posting(count: int = 6) -> GroundedPosting:
    return GroundedPosting(
        index=2,
        name="Acme - AI Engineer",
        role_title="AI Engineer",
        company="Acme",
        summary="Needs an engineer.",
        requirements=[requirement(f"Requirement {n}") for n in range(1, count + 1)],
        score=80,
        must_have_met=6,
        must_have_total=6,
        missing_must_haves=[],
        keywords=KeywordCoverage(covered=[], missing=[], percent=None),
        rank=1,
    )


def sentence(
    text: str,
    refs: tuple[int, ...] = (),
    ids: tuple[str, ...] = ("exp-1",),
) -> ProposedSentence:
    return ProposedSentence(text=text, requirement_refs=list(refs), evidence_ids=list(ids))


def words(count: int, word: str = "word") -> str:
    return " ".join([word] * count)


def proposal(
    sentences: list[ProposedSentence] | None = None, headline: str | None = None
) -> TailorOutput:
    return TailorOutput(
        headline=HEADLINES[0] if headline is None else headline,
        sentences=sentences
        or [sentence(words(35, "alpha"), (1,)), sentence(words(30, "beta"), (2,))],
    )


def test_valid_proposal_has_no_problems() -> None:
    problems = check_proposal(proposal(), INDEX, 6, HEADLINES)
    assert problems.hard == []
    assert problems.soft == []
    assert not problems.any()


def test_sentence_without_valid_id_is_hard() -> None:
    bad = proposal([sentence(words(35, "alpha"), (1,)), sentence(words(30), (2,), ("exp-999",))])
    problems = check_proposal(bad, INDEX, 6, HEADLINES)
    assert any("exp-999" in problem for problem in problems.hard)
    assert problems.soft == []


def test_unknown_id_next_to_valid_is_soft_and_dropped() -> None:
    mixed = proposal(
        [sentence(words(35, "alpha"), (1,)), sentence(words(30), (2,), ("exp-1", "exp-999"))]
    )
    problems = check_proposal(mixed, INDEX, 6, HEADLINES)
    assert problems.hard == []
    assert any("exp-999" in problem for problem in problems.soft)

    grounded = ground_proposal(
        mixed,
        INDEX,
        source_run_id=SOURCE_RUN_ID,
        posting_index=2,
        posting=posting(),
        headline_options=HEADLINES,
    )
    second = grounded.sentences[1]
    assert [item.id for item in second.evidence] == ["exp-1"]
    assert second.dropped_ids == ["exp-999"]


def test_detail_ids_are_valid_evidence() -> None:
    with_detail = proposal(
        [sentence(words(35, "alpha"), (1,), ("exp-1.d1",)), sentence(words(30), (2,))]
    )
    problems = check_proposal(with_detail, INDEX, 6, HEADLINES)
    assert problems.hard == []
    grounded = ground_proposal(
        with_detail,
        INDEX,
        source_run_id=SOURCE_RUN_ID,
        posting_index=2,
        posting=posting(),
        headline_options=HEADLINES,
    )
    (evidence,) = grounded.sentences[0].evidence
    assert evidence.id == "exp-1.d1"
    assert evidence.kind == "detail"
    assert evidence.label == INDEX["exp-1.d1"].label


def test_adjacent_skill_not_in_profile_is_not_a_problem() -> None:
    # A valid sentence citing the Docker evidence may mention Podman: no keyword filter in code.
    adjacent = proposal(
        [
            sentence(
                words(35, "alpha") + " including container tooling such as Podman",
                (1,),
                ("skill-devops",),
            ),
            sentence(words(20, "beta"), (2,)),
        ]
    )
    assert "Podman" not in INDEX["skill-devops"].text
    problems = check_proposal(adjacent, INDEX, 6, HEADLINES)
    assert problems.hard == []
    assert problems.soft == []


def test_59_words_is_hard() -> None:
    short = proposal([sentence(words(30, "alpha"), (1,)), sentence(words(29, "beta"), (2,))])
    problems = check_proposal(short, INDEX, 6, HEADLINES)
    assert any("59" in problem or "60" in problem for problem in problems.hard)
    ok = proposal([sentence(words(30, "alpha"), (1,)), sentence(words(30, "beta"), (2,))])
    assert check_proposal(ok, INDEX, 6, HEADLINES).hard == []


def test_91_words_is_hard() -> None:
    long = proposal([sentence(words(46, "alpha"), (1,)), sentence(words(45, "beta"), (2,))])
    problems = check_proposal(long, INDEX, 6, HEADLINES)
    assert any("91" in problem for problem in problems.hard)


def test_651_chars_is_hard() -> None:
    # 70 words of 9 characters each: 699 characters, inside the word limits.
    long_chars = proposal(
        [sentence(words(35, "abcdefghi"), (1,)), sentence(words(35, "jklmnopqr"), (2,))]
    )
    summary = summary_text(long_chars)
    assert 60 <= len(summary.split()) <= 90
    assert len(summary) > 650
    problems = check_proposal(long_chars, INDEX, 6, HEADLINES)
    assert any("650" in problem or "characters" in problem for problem in problems.hard)


def test_unapproved_headline_is_hard() -> None:
    problems = check_proposal(proposal(headline="Chief AI Visionary"), INDEX, 6, HEADLINES)
    assert any("Chief AI Visionary" in problem for problem in problems.hard)


def test_unknown_ref_dropped() -> None:
    bad_ref = proposal([sentence(words(35, "alpha"), (9,)), sentence(words(30, "beta"), (2,))])
    problems = check_proposal(bad_ref, INDEX, 6, HEADLINES)
    assert problems.hard == []
    assert any("9" in problem for problem in problems.soft)
    grounded = ground_proposal(
        bad_ref,
        INDEX,
        source_run_id=SOURCE_RUN_ID,
        posting_index=2,
        posting=posting(),
        headline_options=HEADLINES,
    )
    first = grounded.sentences[0]
    assert first.requirements == []
    assert first.dropped_refs == [9]


def test_output_rejects_word_count_field() -> None:
    with pytest.raises(ValidationError):
        TailorOutput.model_validate(
            {
                "headline": HEADLINES[0],
                "sentences": [
                    {"text": "alpha", "requirement_refs": [1], "evidence_ids": ["exp-1"]},
                    {"text": "beta", "requirement_refs": [], "evidence_ids": ["exp-1"]},
                ],
                "word_count": 65,
            }
        )


def test_ground_proposal_labels_from_index() -> None:
    grounded = ground_proposal(
        proposal(),
        INDEX,
        source_run_id=SOURCE_RUN_ID,
        posting_index=2,
        posting=posting(),
        headline_options=HEADLINES,
    )
    assert grounded.source_run_id == SOURCE_RUN_ID
    assert grounded.posting_index == 2
    assert grounded.posting_name == "Acme - AI Engineer"
    assert grounded.posting_score == 80
    assert grounded.headline == HEADLINES[0]
    assert grounded.headline_options == HEADLINES
    assert grounded.word_count == len(grounded.summary.split())
    assert grounded.summary == summary_text(proposal())

    first = grounded.sentences[0]
    assert first.text == words(35, "alpha")
    (ref,) = first.requirements
    assert (ref.ref, ref.requirement, ref.priority, ref.status) == (
        1,
        "Requirement 1",
        "must_have",
        "met",
    )
    (evidence,) = first.evidence
    assert evidence.id == "exp-1"
    assert evidence.kind == "experience"
    assert evidence.label == INDEX["exp-1"].label
    assert first.dropped_ids == []
    assert first.dropped_refs == []

    second = grounded.sentences[1]
    assert [r.ref for r in second.requirements] == [2]
