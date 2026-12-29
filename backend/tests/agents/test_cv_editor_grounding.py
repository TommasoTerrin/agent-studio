import pytest

from app.agents.cv_editor.grounding import check_rewrite, ground_rewrite
from app.agents.cv_editor.prompt import target_view
from app.agents.cv_editor.schemas import (
    ExperienceTarget,
    ProjectTarget,
    ProposedSentence,
    RewriteOutput,
    SummaryTarget,
    Target,
)
from app.profile import EvidenceIndex, load_profile

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)
BASE_VERSION = "0123456789ab"
SUMMARY = SummaryTarget()
EXP_2 = ExperienceTarget(type="experience", id="exp-2")
EXP_3 = ExperienceTarget(type="experience", id="exp-3")
PROJ_1 = ProjectTarget(type="project", id="proj-1")


def sentence(text: str, *ids: str) -> ProposedSentence:
    return ProposedSentence(text=text, evidence_ids=list(ids))


def output(*sentences: ProposedSentence) -> RewriteOutput:
    return RewriteOutput(sentences=list(sentences))


def check(target: Target, rewrite: RewriteOutput):
    view = target_view(PROFILE, target)
    return check_rewrite(rewrite, view.allowed_ids, view.limits, view.source_text)


def ground(target: Target, rewrite: RewriteOutput):
    view = target_view(PROFILE, target)
    return ground_rewrite(
        rewrite,
        INDEX,
        target=target,
        base_version=BASE_VERSION,
        before=view.before,
        allowed_ids=view.allowed_ids,
    )


def test_rewrite_with_only_own_ids_has_no_problems() -> None:
    # exp-2 facts: 60% and p95 are in exp-2.d1, the 2020 and 2022 dates are the role's own.
    rewrite = output(
        sentence(
            "Cut p95 latency of the shipment-tracking API by 60% through PostgreSQL tuning.",
            "exp-2.d1",
        )
    )
    problems = check(EXP_2, rewrite)
    assert problems.hard == []
    assert problems.soft == []
    assert not problems.any()


def test_other_item_id_is_dropped_not_allowed() -> None:
    # exp-3.d1 is a real profile id, but it is not evidence of exp-2.
    rewrite = output(
        sentence(
            "Shipped LLM document tools with schema-validated outputs.", "exp-3.d1", "exp-2.d1"
        )
    )
    problems = check(EXP_2, rewrite)
    assert problems.hard == []
    assert any("exp-3.d1" in problem for problem in problems.soft)

    proposal = ground(EXP_2, rewrite)
    (row,) = proposal.why
    assert [item.id for item in row.evidence] == ["exp-2.d1"]
    assert row.dropped_ids == ["exp-3.d1"]


def test_sentence_with_only_foreign_ids_is_hard() -> None:
    rewrite = output(
        sentence("Shipped LLM document tools with schema-validated outputs.", "exp-3.d1")
    )
    problems = check(EXP_2, rewrite)
    assert any("exp-3.d1" in problem for problem in problems.hard)


def test_unknown_id_next_to_valid_is_soft_and_dropped() -> None:
    rewrite = output(
        sentence("Cut p95 latency by 60% through PostgreSQL tuning.", "exp-2.d1", "exp-99")
    )
    problems = check(EXP_2, rewrite)
    assert problems.hard == []
    assert any("exp-99" in problem for problem in problems.soft)
    (row,) = ground(EXP_2, rewrite).why
    assert row.dropped_ids == ["exp-99"]


def test_invented_number_is_hard() -> None:
    # exp-2 states 60% and 40 to 8 minutes; 75% is invented for this item.
    rewrite = output(
        sentence("Cut p95 latency of the API by 75% through PostgreSQL tuning.", "exp-2.d1")
    )
    problems = check(EXP_2, rewrite)
    assert any("75%" in problem for problem in problems.hard)


def test_numbers_in_source_are_allowed() -> None:
    rewrite = output(
        sentence(
            "Reduced deployment time from 40 to 8 minutes within the 2020-2022 role.",
            "exp-2.d2",
        )
    )
    problems = check(EXP_2, rewrite)
    assert problems.hard == []
    assert problems.soft == []


def test_description_limit_900() -> None:
    at_limit = output(sentence("a" * 900, "exp-2.d1"))
    assert check(EXP_2, at_limit).hard == []
    over = output(sentence("a" * 900, "exp-2.d1"), sentence("b", "exp-2.d2"))
    problems = check(EXP_2, over)
    assert any("900" in problem for problem in problems.hard)


def test_project_description_limit_900() -> None:
    over = output(sentence("a" * 900, "proj-1.d1"), sentence("b", "proj-1.d2"))
    problems = check(PROJ_1, over)
    assert any("900" in problem for problem in problems.hard)


def test_summary_limits_90_words_650_chars() -> None:
    ninety = output(sentence(" ".join(["alpha"] * 90), "exp-2.d1"))
    problems = check(SUMMARY, ninety)
    assert problems.hard == []
    assert problems.words == 90

    too_many_words = output(sentence(" ".join(["alpha"] * 91), "exp-2.d1"))
    assert any(
        "90" in problem or "91" in problem for problem in check(SUMMARY, too_many_words).hard
    )

    too_many_chars = output(
        sentence(" ".join(["abcdefghi"] * 46), "exp-2.d1"),
        sentence(" ".join(["jklmnopqr"] * 20), "exp-2.d2"),
    )
    problems = check(SUMMARY, too_many_chars)
    assert problems.words <= 90
    assert problems.chars > 650
    assert any("650" in problem for problem in problems.hard)


def test_summary_accepts_any_profile_evidence_id() -> None:
    rewrite = output(sentence("Built Python services on PostgreSQL for years.", "skill-backend"))
    problems = check(SUMMARY, rewrite)
    assert problems.hard == []
    assert problems.soft == []


def test_blank_text_is_hard() -> None:
    rewrite = output(sentence("   ", "exp-2.d1"))
    problems = check(EXP_2, rewrite)
    assert any("blank" in problem.lower() for problem in problems.hard)


def test_message_lists_every_offending_id_and_number() -> None:
    rewrite = output(
        sentence("Cut p95 latency by 75% through PostgreSQL tuning.", "exp-2.d1", "exp-99"),
        sentence("Ran evaluations below 1% error.", "exp-3.d1"),
    )
    message = check(EXP_2, rewrite).message()
    assert "75%" in message
    assert "exp-99" in message
    assert "exp-3.d1" in message
    assert "words" in message and "characters" in message


def test_ground_rewrite_builds_the_card() -> None:
    rewrite = output(
        sentence("Cut p95 latency by 60% through PostgreSQL tuning.", "exp-2.d1"),
        sentence("Owned the containerised pipeline for four services.", "exp-2", "exp-2.d2"),
    )
    proposal = ground(EXP_2, rewrite)
    assert proposal.target == EXP_2
    assert proposal.base_version == BASE_VERSION
    assert proposal.before == PROFILE.experience[1].description
    assert proposal.text == (
        "Cut p95 latency by 60% through PostgreSQL tuning. "
        "Owned the containerised pipeline for four services."
    )
    assert proposal.words == len(proposal.text.split())
    assert proposal.chars == len(proposal.text)
    assert [row.sentence for row in proposal.why] == [
        "Cut p95 latency by 60% through PostgreSQL tuning.",
        "Owned the containerised pipeline for four services.",
    ]
    first, second = proposal.why
    assert [item.id for item in first.evidence] == ["exp-2.d1"]
    assert first.evidence[0].kind == "detail"
    assert first.evidence[0].label == INDEX["exp-2.d1"].label
    assert [item.id for item in second.evidence] == ["exp-2", "exp-2.d2"]


def test_ground_rewrite_deduplicates_kept_ids() -> None:
    rewrite = output(
        sentence("Cut p95 latency by 60% through PostgreSQL tuning.", "exp-2.d1", "exp-2.d1")
    )
    (row,) = ground(EXP_2, rewrite).why
    assert [item.id for item in row.evidence] == ["exp-2.d1"]
