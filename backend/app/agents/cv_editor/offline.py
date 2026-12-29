"""Deterministic offline rewrite for `AGENT_MODEL=test`, built only from the target's own text.

The offline model echoes the target: its current description (or the summary) unchanged, citing
the item's own ids. A rewrite that fails the code rules can never come out of it.
"""

from typing import Any

from pydantic import TypeAdapter, ValidationError

from app.agents.cv_editor.schemas import ProposedSentence, RewriteOutput
from app.agents.registry import AgentExecutionError
from app.agents.screening.prompt import extract_tag

MAX_IDS = 8
_JSON_OBJECT = TypeAdapter(dict[str, Any])


def _block(prompt: str, name: str) -> dict[str, Any]:
    """One tagged JSON object of the prompt; malformed input fails the run, never a guess."""
    try:
        return _JSON_OBJECT.validate_json(extract_tag(prompt, name))
    except ValidationError as exc:
        raise AgentExecutionError(
            "agent_output_invalid", "The offline rewrite prompt is malformed."
        ) from exc


def _clean(text: str) -> str:
    return " ".join(text.split())


def _own_ids(item: dict[str, Any]) -> list[str]:
    """The item's id and its detail ids, in profile order."""
    ids: list[str] = [str(item.get("id", ""))]
    details: list[dict[str, Any]] = item.get("details", [])
    ids += [str(detail.get("id", "")) for detail in details]
    return [evidence_id for evidence_id in ids if evidence_id][:MAX_IDS]


def _item_rewrite(payload: dict[str, Any]) -> RewriteOutput:
    ids = _own_ids(payload)
    details: list[dict[str, Any]] = payload.get("details", [])
    text = _clean(str(payload.get("description", "")))
    if not text and details:
        text = _clean(str(details[0].get("text", "")))
    if not text and payload.get("type") == "project":
        text = _clean(str(payload.get("name", "")))
    if not text:
        text = _clean(f"{payload.get('role', '')} at {payload.get('org', '')}")
    return RewriteOutput(sentences=[ProposedSentence(text=text, evidence_ids=ids)])


def _summary_rewrite(profile: dict[str, Any]) -> RewriteOutput:
    text = _clean(str(profile.get("summary", "")))
    if not text:
        identity: dict[str, Any] = profile.get("identity", {})
        text = _clean(str(identity.get("headline", "")))
    ids: list[str] = []
    for key in ("experience", "projects", "skill_groups"):
        items: list[dict[str, Any]] = profile.get(key, [])
        for item in items:
            ids.extend(_own_ids(item))
        if ids:
            break
    return RewriteOutput(sentences=[ProposedSentence(text=text, evidence_ids=ids[:MAX_IDS])])


def make_test_rewrite(prompt: str) -> RewriteOutput:
    """The offline responder: reads the target back from the prompt, never calls a model."""
    payload = _block(prompt, "rewrite_target")
    if payload.get("type") == "summary":
        return _summary_rewrite(_block(prompt, "candidate_profile"))
    return _item_rewrite(payload)
