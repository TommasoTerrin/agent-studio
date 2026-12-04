import pytest
from pydantic import SecretStr
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.function import FunctionModel

from app.agents.model_factory import build_model
from app.agents.prospect.profile import EvidenceIndex, load_profile
from app.agents.prospect.prompt import build_user_prompt
from app.agents.prospect.schemas import ProspectBrief, ProspectReport
from app.agents.registry import AgentExecutionError
from app.core.settings import Settings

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


def test_other_providers_pass_through_unchanged(settings: Settings) -> None:
    s = settings.model_copy(update={"agent_model": "openai:gpt-whatever"})
    assert build_model(s) == ("openai:gpt-whatever", None)


async def test_test_model_is_deterministic_and_grounded(settings: Settings) -> None:
    profile = load_profile(PROFILE_PATH)
    model, _ = build_model(settings, profile)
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
    model, _ = build_model(settings, profile)
    assert not isinstance(model, str)
    agent = Agent(model, output_type=NativeOutput(ProspectReport))
    result = await agent.run(build_user_prompt(brief("x" * 60), profile))
    assert result.output.recommendation.level == "weak_fit"


def test_blank_api_key_counts_as_missing(settings: Settings) -> None:
    s = settings.model_copy(
        update={"agent_model": "anthropic:claude-opus-5-5", "anthropic_api_key": SecretStr("")}
    )
    with pytest.raises(AgentExecutionError) as exc:
        build_model(s)
    assert exc.value.code == "agent_not_configured"
