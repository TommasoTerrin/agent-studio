"""Rewrite prompt construction: what the model sees of the profile for one rewrite target.

An item rewrite sees only the candidate's name and headline and the item with its details: no
other item, no summary, never the contacts. A summary rewrite sees the whole profile block.
The instruction is untrusted data and, like the target text, every `<` in it is written `&lt;`.
"""

import json
from dataclasses import dataclass

from app.agents.cv_editor.grounding import Limits
from app.agents.cv_editor.schemas import ExperienceTarget, SummaryTarget, Target
from app.agents.screening.prompt import neutralise, profile_block
from app.profile import EvidenceIndex
from app.profile.schema import (
    MAX_SUMMARY_CHARS,
    MAX_SUMMARY_WORDS,
    Experience,
    Profile,
    Project,
)

DESCRIPTION_MAX = 900


@dataclass(frozen=True, slots=True)
class TargetView:
    """Everything code needs to know about a target: what to show, what it may cite, its limit."""

    payload_json: str
    before: str
    allowed_ids: tuple[str, ...]
    source_text: str
    limits: Limits


def _experience(profile: Profile, item_id: str) -> Experience:
    item = next((e for e in profile.experience if e.id == item_id), None)
    if item is None:
        raise LookupError(f"no experience {item_id} in the profile")
    return item


def _project(profile: Profile, item_id: str) -> Project:
    item = next((p for p in profile.projects if p.id == item_id), None)
    if item is None:
        raise LookupError(f"no project {item_id} in the profile")
    return item


def _item_facts(lines: list[str]) -> str:
    """The target's own text, without ids: the only numbers a rewrite of it may state."""
    return "\n".join(line for line in lines if line)


def profile_facts(profile: Profile) -> str:
    """All human text of the profile, without ids or metadata: the summary's number source."""
    lines: list[str] = [
        profile.identity.name,
        profile.identity.headline,
        profile.summary,
        *profile.headline_options,
    ]
    for experience in profile.experience:
        lines += [
            experience.kind,
            experience.org,
            experience.role,
            experience.start,
            experience.end or "",
            experience.description,
            *(detail.text for detail in experience.details),
        ]
    for education in profile.education:
        lines += [education.institution, education.degree, education.date]
    for language in profile.languages:
        lines += [language.name, language.level]
    for group in profile.skill_groups:
        lines += [
            group.label,
            *group.items,
            group.note or "",
            *(detail.text for detail in group.details),
        ]
    for project in profile.projects:
        lines += [
            project.name,
            project.description,
            project.url or "",
            *(detail.text for detail in project.details),
        ]
    if profile.practices is not None:
        lines += [profile.practices.title, *profile.practices.items]
    return _item_facts(lines)


def target_view(profile: Profile, target: Target) -> TargetView:
    if isinstance(target, SummaryTarget):
        return TargetView(
            payload_json=json.dumps({"type": "summary"}),
            before=profile.summary,
            allowed_ids=tuple(EvidenceIndex.from_profile(profile)),
            source_text=profile_facts(profile),
            limits=Limits(max_chars=MAX_SUMMARY_CHARS, max_words=MAX_SUMMARY_WORDS),
        )
    if isinstance(target, ExperienceTarget):
        experience = _experience(profile, target.id)
        payload = {"type": "experience", **experience.model_dump(mode="json", exclude_none=True)}
        return TargetView(
            payload_json=json.dumps(payload, ensure_ascii=False),
            before=experience.description,
            allowed_ids=(experience.id, *(detail.id for detail in experience.details)),
            source_text=_item_facts(
                [
                    experience.kind,
                    experience.org,
                    experience.role,
                    experience.start,
                    experience.end or "",
                    experience.description,
                    *(detail.text for detail in experience.details),
                ]
            ),
            limits=Limits(max_chars=DESCRIPTION_MAX),
        )
    project = _project(profile, target.id)
    payload = {"type": "project", **project.model_dump(mode="json", exclude_none=True)}
    return TargetView(
        payload_json=json.dumps(payload, ensure_ascii=False),
        before=project.description,
        allowed_ids=(project.id, *(detail.id for detail in project.details)),
        source_text=_item_facts(
            [
                project.name,
                project.description,
                project.url or "",
                *(detail.text for detail in project.details),
            ]
        ),
        limits=Limits(max_chars=DESCRIPTION_MAX),
    )


def build_rewrite_prompt(profile: Profile, target: Target, instruction: str | None) -> str:
    """Profile then target then instruction: the profile block is a cache-friendly prefix."""
    view = target_view(profile, target)
    profile_json = (
        profile_block(profile)
        if isinstance(target, SummaryTarget)
        else json.dumps(
            {"name": profile.identity.name, "headline": profile.identity.headline},
            ensure_ascii=False,
        )
    )
    return "\n".join(
        [
            f"<candidate_profile>\n{profile_json}\n</candidate_profile>",
            f"<rewrite_target>\n{neutralise(view.payload_json)}\n</rewrite_target>",
            f"<instruction>\n{neutralise(instruction or '')}\n</instruction>",
        ]
    )
