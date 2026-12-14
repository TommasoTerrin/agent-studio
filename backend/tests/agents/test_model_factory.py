import pytest
from pydantic import SecretStr
from pydantic_ai import Agent, ModelResponse, NativeOutput, TextPart
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.function import FunctionModel

from app.agents import model_factory
from app.agents.model_factory import build_model
from app.agents.prospect.offline import make_test_report
from app.agents.prospect.prompt import build_user_prompt
from app.agents.prospect.schemas import ProspectBrief, ProspectReport
from app.agents.registry import AgentExecutionError
from app.core.settings import Settings
from app.profile import EvidenceIndex, Profile, load_profile

pytestmark = pytest.mark.unit

PROFILE_PATH = "profiles/example.synthetic.yaml"


def brief(jd: str) -> ProspectBrief:
    return ProspectBrief(company_name="Acme", role_title="Engineer", job_description=jd)


def test_anthropic_model_with_effort(settings: Settings) -> None:
    s = settings.model_copy(
        update={
            "agent_model": "anthropic:claude-opus-5-5",
            "anthropic_api_key": SecretStr("sk-not-real"),
            "agent_effort": "medium",
        }
    )
    model, model_settings = build_model(s)
    assert isinstance(model, AnthropicModel)
    assert model_settings is not None
    assert model_settings.get("anthropic_effort") == "medium"  # pyright: ignore[reportAttributeAccessIssue]


def test_anthropic_requires_api_key(settings: Settings) -> None:
    s = settings.model_copy(update={"agent_model": "anthropic:claude-opus-5-5"})
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"


def test_other_providers_pass_through_to_pydantic_ai(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    resolved = FunctionModel(lambda _m, _i: ModelResponse(parts=[TextPart("x")]))
    seen: list[str] = []

    def fake_infer(name: str) -> FunctionModel:
        seen.append(name)
        return resolved

    monkeypatch.setattr(model_factory, "infer_model", fake_infer)
    s = settings.model_copy(update={"agent_model": "other:some-model"})
    assert build_model(s) == (resolved, None)
    assert seen == ["other:some-model"]


@pytest.mark.parametrize("name", ["openai:gpt-whatever", "anthropic:", "nonsense"])
def test_unresolvable_model_is_not_configured(settings: Settings, name: str) -> None:
    s = settings.model_copy(update={"agent_model": name})
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"


async def test_test_model_is_deterministic_and_grounded(settings: Settings) -> None:
    profile = load_profile(PROFILE_PATH)
    model, _ = build_model(settings, lambda prompt: make_test_report(profile, prompt))
    assert isinstance(model, FunctionModel)
    agent = Agent(model, output_type=NativeOutput(ProspectReport))
    prompt = build_user_prompt(
        brief(
            "We need a backend engineer with Python and PostgreSQL experience, "
            "plus 5 years of Rust in production for our platform."
        ),
        profile,
    )
    first = (await agent.run(prompt)).output
    second = (await agent.run(prompt)).output
    assert first == second
    index = EvidenceIndex.from_profile(profile)
    assert first.matches
    assert all(i in index for m in first.matches for i in m.evidence_ids)
    assert all(i in index for i in first.relevant_experience_ids)
    assert "Rust" in [g.requirement for g in first.gaps]
    assert "Rust" not in [m.requirement for m in first.matches]


async def test_test_model_makes_no_network_calls(settings: Settings) -> None:
    profile = load_profile(PROFILE_PATH)
    model, _ = build_model(settings, lambda prompt: make_test_report(profile, prompt))
    assert not isinstance(model, str)
    agent = Agent(model, output_type=NativeOutput(ProspectReport))
    result = await agent.run(build_user_prompt(brief("x" * 60), profile))
    assert result.output.recommendation.level == "weak_fit"


def _big_profile() -> Profile:
    names = [f"Skill{n}" for n in range(15)]
    mention = (" ".join(names) + " " + "x" * 400)[:480]
    return Profile.model_validate(
        {
            "identity": {"name": "A", "headline": "H"},
            "summary": "S",
            "headline_options": ["H"],
            "skill_groups": [
                {
                    "id": "skill-big",
                    "label": "Big",
                    "items": [*names, "Go"],
                    "details": [{"id": f"skill-big.d{n}", "text": mention} for n in range(3)],
                }
            ],
        }
    )


def _prompt(profile: Profile, jd: str) -> str:
    return build_user_prompt(brief(jd), profile)


def test_test_model_respects_report_limits() -> None:
    profile = _big_profile()
    jd = " ".join(f"Skill{n}" for n in range(15)) + " are all needed for this position."
    report = make_test_report(profile, _prompt(profile, jd))
    assert len(report.matches) == 12
    assert all(len(m.explanation) <= 800 for m in report.matches)


def test_test_model_matches_skills_on_word_boundaries() -> None:
    profile = _big_profile()
    jd = "We want a good engineer who knows Go and more, for a backend platform."
    report = make_test_report(profile, _prompt(profile, jd))
    assert [m.requirement for m in report.matches] == ["Go"]
    jd = "We want a good engineer, a very good one indeed, for a backend platform."
    report = make_test_report(profile, _prompt(profile, jd))
    assert report.matches == []


def test_test_model_gaps_have_no_trailing_punctuation() -> None:
    profile = load_profile(PROFILE_PATH)
    report = make_test_report(
        profile,
        _prompt(profile, "A backend role on our platform with production experience in Rust."),
    )
    gap = next(g for g in report.gaps if g.requirement.startswith("Rust"))
    assert gap.requirement == "Rust"
    assert gap.explanation == "No evidence of Rust in the candidate profile."


def test_blank_api_key_counts_as_missing(settings: Settings) -> None:
    s = settings.model_copy(
        update={"agent_model": "anthropic:claude-opus-5-5", "anthropic_api_key": SecretStr("")}
    )
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"
