"""The only module that knows about model providers.

`anthropic:*` builds an `AnthropicModel`; `test` is a deterministic offline model; anything else
is passed to Pydantic AI unchanged and resolved there (`infer_model`); a string it cannot resolve
is `agent_not_configured`.
"""

import re
from collections.abc import AsyncIterator

from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import ModelMessage, ModelRequest, UserPromptPart
from pydantic_ai.models import Model, infer_model
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.settings import ModelSettings

from app.agents.prospect.profile import CandidateProfile, EvidenceIndex, load_profile
from app.agents.prospect.prompt import extract_field
from app.agents.prospect.schemas import (
    Gap,
    ProspectReport,
    Recommendation,
    RequirementMatch,
)
from app.agents.registry import AgentExecutionError
from app.core.settings import Settings

TEST_MODEL_NAME = "test"

_STOPWORDS = frozenset(
    {
        "and",
        "the",
        "for",
        "with",
        "our",
        "you",
        "your",
        "will",
        "this",
        "that",
        "are",
        "from",
        "have",
        "has",
        "not",
        "all",
        "any",
        "years",
        "year",
        "experience",
        "strong",
        "good",
        "great",
        "excellent",
        "ability",
        "work",
        "team",
    }
)
_CAPITALISED = re.compile(r"(?<=[a-z,;:(] )[A-Z][A-Za-z+#.]{2,}")
_MAX_CHUNK = 40
_MAX_MATCHES = 12  # ProspectReport.matches max_length
_MAX_EXPLANATION = 800  # RequirementMatch.explanation max_length


def _mentions(text: str, term: str) -> bool:
    """`term` occurs in `text` as a whole word ("Go" not in "good"; works for "C++", "C#")."""
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def build_model(
    settings: Settings, profile: CandidateProfile | None = None
) -> tuple[Model | str, ModelSettings | None]:
    name = settings.agent_model
    if name == TEST_MODEL_NAME:
        profile = profile or load_profile(settings.candidate_profile_path)
        return _test_model(profile), None
    provider, _, model_id = name.partition(":")
    if provider == "anthropic":
        if not model_id:
            raise AgentExecutionError("agent_not_configured", "AGENT_MODEL names no model id.")
        if settings.anthropic_api_key is None or not settings.anthropic_api_key.get_secret_value():
            raise AgentExecutionError(
                "agent_not_configured", "ANTHROPIC_API_KEY is not set for a real model run."
            )
        model = AnthropicModel(
            model_id,
            provider=AnthropicProvider(api_key=settings.anthropic_api_key.get_secret_value()),
        )
        return model, AnthropicModelSettings(anthropic_effort=settings.agent_effort)
    # Resolve now, so an unknown or uninstalled provider fails with a stable code instead of a
    # raw exception in the middle of a run.
    try:
        return infer_model(name), None
    except (UserError, ImportError, ValueError) as exc:
        raise AgentExecutionError(
            "agent_not_configured", "AGENT_MODEL names a model that cannot be used here."
        ) from exc


def _last_user_prompt(messages: list[ModelMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, ModelRequest):
            for part in reversed(message.parts):
                if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                    return part.content
    return ""


def make_test_report(profile: CandidateProfile, prompt: str) -> ProspectReport:
    """Deterministic, grounded report: skills named in the job description become matches
    (citing the profile's own evidence ids); unknown capitalised terms become gaps."""
    index = EvidenceIndex.from_profile(profile)
    jd = extract_field(prompt, "job_description")
    role = extract_field(prompt, "role_title")
    company = extract_field(prompt, "company_name")
    jd_lower = jd.lower()

    matches: list[RequirementMatch] = []
    for skill in profile.skills:
        evidence = [i for i in skill.evidence if i in index][:3]
        if evidence and _mentions(jd_lower, skill.name.lower()):
            explanation = f"The profile shows {skill.name} in: " + "; ".join(
                index[i].label for i in evidence
            )
            matches.append(
                RequirementMatch(
                    requirement=skill.name,
                    strength="strong" if len(evidence) >= 2 else "partial",
                    explanation=_clip(explanation, _MAX_EXPLANATION),
                    evidence_ids=evidence,
                )
            )
            if len(matches) == _MAX_MATCHES:
                break

    corpus = " ".join(
        [profile.candidate.summary, *(s.name for s in profile.skills)]
        + [item.label + " " + item.text for item in index.values()]
    ).lower()
    matched = {m.requirement.lower() for m in matches}
    gaps: list[Gap] = []
    seen: set[str] = set()
    for found in _CAPITALISED.findall(jd):
        word = found.rstrip(".")
        key = word.lower()
        if key in seen or key in _STOPWORDS or key in corpus or key in matched:
            continue
        seen.add(key)
        gaps.append(
            Gap(
                requirement=word,
                explanation=f"No evidence of {word} in the candidate profile.",
                mitigation="Adjacent experience may transfer; confirm in conversation.",
            )
        )
        if len(gaps) == 5:
            break

    experience_ids: list[str] = []
    for m in matches:
        for i in m.evidence_ids:
            if index[i].kind == "experience" and i not in experience_ids:
                experience_ids.append(i)
    if not experience_ids and profile.experiences:
        experience_ids = [profile.experiences[0].id]

    strong = sum(m.strength == "strong" for m in matches)
    if matches and strong >= 3 and not gaps:
        level = "strong_fit"
    elif len(matches) >= 2 and len(gaps) <= len(matches):
        level = "good_fit"
    elif matches:
        level = "partial_fit"
    else:
        level = "weak_fit"

    name = profile.candidate.name
    return ProspectReport(
        opportunity_summary=f"{role} at {company}: {jd[:200].strip()}",
        candidate_headline=profile.candidate.headline,
        matches=matches,
        gaps=gaps,
        relevant_experience_ids=experience_ids[:6],
        value_proposition=[
            f"{m.requirement}: {index[m.evidence_ids[0]].label}" for m in matches[:3]
        ]
        or [profile.candidate.headline],
        introduction=f"{name} is interested in the {role} role at {company}.",
        recommendation=Recommendation(
            level=level,  # pyright: ignore[reportArgumentType]
            rationale=f"{len(matches)} requirement(s) matched, {len(gaps)} gap(s) identified.",
        ),
    )


def _test_model(profile: CandidateProfile) -> FunctionModel:
    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        report = make_test_report(profile, _last_user_prompt(messages))
        return ModelResponse(parts=[TextPart(report.model_dump_json())])

    async def stream(messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        text = make_test_report(profile, _last_user_prompt(messages)).model_dump_json()
        for start in range(0, len(text), _MAX_CHUNK):
            yield text[start : start + _MAX_CHUNK]

    return FunctionModel(respond, stream_function=stream, model_name=TEST_MODEL_NAME)
