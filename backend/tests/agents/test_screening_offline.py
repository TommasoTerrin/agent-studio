from app.agents.screening.offline import make_test_analysis
from app.agents.screening.prompt import build_posting_prompt
from app.agents.screening.schemas import PostingAnalysis
from app.profile import EvidenceIndex, load_profile

PROFILE = load_profile("profiles/example.synthetic.yaml")


def analysis_for(text: str) -> PostingAnalysis:
    return make_test_analysis(PROFILE, build_posting_prompt(PROFILE, "", text))


def test_offline_analysis_is_valid_and_deterministic() -> None:
    text = "We need Python and PostgreSQL experience for our backend team."
    first = analysis_for(text)
    second = analysis_for(text)
    assert first == second
    assert isinstance(first, PostingAnalysis)
    assert first.role_title == text
    assert first.summary == text
    assert first.requirements


def test_offline_evidence_ids_exist() -> None:
    index = EvidenceIndex.from_profile(PROFILE)
    analysis = analysis_for("Python and Docker are required for this role.")
    assert all(
        i in index for requirement in analysis.requirements for i in requirement.evidence_ids
    )


def test_offline_must_have_from_required_sentence() -> None:
    required = analysis_for("Python is required for this role.")
    python = next(r for r in required.requirements if r.requirement == "Python")
    assert python.priority == "must_have"

    optional = analysis_for("Experience with Docker would be nice.")
    docker = next(r for r in optional.requirements if r.requirement == "Docker")
    assert docker.priority == "nice_to_have"


def test_offline_unknown_terms_are_missing_must_haves() -> None:
    analysis = analysis_for("We need Python and Rust for our platform.")
    rust = next(r for r in analysis.requirements if r.requirement == "Rust")
    assert rust.status == "missing"
    assert rust.priority == "must_have"
    assert rust.evidence_ids == []


def test_offline_general_fit_fallback() -> None:
    analysis = analysis_for("A quiet office.")
    assert len(analysis.requirements) == 1
    requirement = analysis.requirements[0]
    assert requirement.requirement == "General fit"
    assert requirement.priority == "nice_to_have"
    assert requirement.status == "missing"
