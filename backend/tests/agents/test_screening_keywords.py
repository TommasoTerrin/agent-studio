from typing import Any

from app.agents.screening.keywords import extract_keywords, keyword_coverage
from app.agents.screening.text import mentions, profile_corpus
from app.profile import Profile

POSTING_50 = "We need a backend engineer with Python, FastAPI and Kubernetes. AWS is a plus."


def _profile(**overrides: Any) -> Profile:
    data: dict[str, Any] = {
        "metadata": {"synthetic": True, "version": 2},
        "language": "en",
        "identity": {"name": "Alex Example", "headline": "Backend Engineer"},
        "summary": "Backend engineer.",
        "headline_options": ["Backend Engineer"],
        "experience": [],
        "education": [],
        "languages": [],
        "skill_groups": [],
        "projects": [],
        "practices": {"title": "Workflow", "items": ["Small PRs"]},
    }
    data.update(overrides)
    return Profile.model_validate(data)


def _worked_profile() -> Profile:
    return _profile(
        skill_groups=[{"id": "skill-backend", "label": "Backend", "items": ["Python", "FastAPI"]}],
        experience=[
            {
                "id": "exp-1",
                "org": "Acme",
                "role": "Engineer",
                "start": "2020-01",
                "description": "Built services.",
            }
        ],
    )


def test_mentions_word_boundaries() -> None:
    assert mentions("good", "go") is False
    assert mentions("c++ and go", "c++") is True
    assert mentions("Go is fun", "go") is True


def test_worked_example_coverage_50() -> None:
    profile = _worked_profile()
    assert [keyword.key for keyword in extract_keywords(POSTING_50, profile)] == [
        "python",
        "fastapi",
        "kubernetes",
        "aws",
    ]
    coverage = keyword_coverage(POSTING_50, profile)
    assert coverage.covered == ["Python", "FastAPI"]
    assert coverage.missing == ["Kubernetes", "AWS"]
    assert coverage.percent == 50


def test_sentence_initial_word_ignored() -> None:
    assert extract_keywords("Django is a framework. Flask too.", _profile()) == []


def test_acronym_found_anywhere() -> None:
    keys = [keyword.key for keyword in extract_keywords("We use SQL and AWS daily.", _profile())]
    assert "sql" in keys
    assert "aws" in keys


def test_stopwords_dropped() -> None:
    keys = [
        keyword.key
        for keyword in extract_keywords("We need five Years of Team Experience.", _profile())
    ]
    assert "years" not in keys
    assert "team" not in keys
    assert "experience" not in keys


def test_at_most_40_keywords() -> None:
    text = "x " + " ".join(f"Term{index}zz" for index in range(45))
    assert len(extract_keywords(text, _profile())) == 40


def test_no_keywords_gives_none() -> None:
    coverage = keyword_coverage("we build things", _profile())
    assert coverage.covered == []
    assert coverage.missing == []
    assert coverage.percent is None


def test_extraction_is_deterministic() -> None:
    first = extract_keywords(POSTING_50, _worked_profile())
    second = extract_keywords(POSTING_50, _worked_profile())
    assert first == second


def test_profile_corpus_includes_details() -> None:
    profile = _profile(
        experience=[
            {
                "id": "exp-1",
                "org": "Acme",
                "role": "Engineer",
                "start": "2020-01",
                "description": "",
                "details": [{"id": "exp-1.d1", "text": "Wrote Rust services."}],
            }
        ]
    )
    assert "rust" in profile_corpus(profile).lower()
