from typing import Any

import pytest
from pydantic import ValidationError

from app.agents.cv_editor.definition import CvEditorAgent
from app.agents.cv_editor.schemas import RewriteInput
from app.core.errors import AppError
from app.core.settings import Settings
from app.profile import load_profile
from app.profile.store import ProfileStore

pytestmark = pytest.mark.unit

PROFILE = load_profile("profiles/example.synthetic.yaml")
STORE = ProfileStore.from_profile(PROFILE)
VERSION = STORE.current.version


def editor(settings: Settings, cost: int = 1) -> CvEditorAgent:
    return CvEditorAgent(settings.model_copy(update={"credits_cv_edit_cost": cost}), STORE)


def payload(target: dict[str, Any] | None = None, **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "kind": "rewrite",
        "target": {"type": "summary"} if target is None else target,
        "base_version": VERSION,
    }
    data.update(overrides)
    return data


def validated(subject: CvEditorAgent, data: dict[str, Any]) -> Any:
    return subject.input_model.model_validate(data)


def test_cost_comes_from_settings(settings: Settings) -> None:
    subject = editor(settings, cost=4)
    brief = validated(subject, payload())
    assert subject.id == "cv-editor"
    assert subject.name
    assert subject.description
    assert subject.credit_cost == 4
    assert subject.cost_unit_size == 1
    assert subject.action_costs == {}
    assert subject.credit_cost_for(brief) == 4


def test_requires_admin(settings: Settings) -> None:
    subject = editor(settings)
    targets = [
        {"type": "summary"},
        {"type": "experience", "id": PROFILE.experience[0].id},
        {"type": "project", "id": PROFILE.projects[0].id},
    ]
    briefs = [validated(subject, payload(target)) for target in targets]
    assert all(subject.requires_admin(brief) is True for brief in briefs)


def test_source_run_id_is_none(settings: Settings) -> None:
    subject = editor(settings)
    assert subject.source_run_id(validated(subject, payload())) is None


def test_unknown_target_is_invalid_target(settings: Settings) -> None:
    subject = editor(settings)
    brief = validated(subject, payload({"type": "experience", "id": "exp-999"}))
    with pytest.raises(AppError) as exc:
        subject.check_input(brief)
    assert exc.value.code == "invalid_target"
    assert exc.value.status == 422


def test_id_of_another_kind_is_invalid_target(settings: Settings) -> None:
    subject = editor(settings)
    brief = validated(subject, payload({"type": "project", "id": PROFILE.experience[0].id}))
    with pytest.raises(AppError) as exc:
        subject.check_input(brief)
    assert exc.value.code == "invalid_target"


def test_known_targets_pass_check_input(settings: Settings) -> None:
    subject = editor(settings)
    targets = [
        {"type": "summary"},
        {"type": "experience", "id": PROFILE.experience[0].id},
        {"type": "project", "id": PROFILE.projects[0].id},
    ]
    for target in targets:
        subject.check_input(validated(subject, payload(target)))


def test_conversation_title_names_the_target(settings: Settings) -> None:
    subject = editor(settings)
    summary = validated(subject, payload())
    experience = validated(subject, payload({"type": "experience", "id": PROFILE.experience[0].id}))
    assert subject.conversation_title(summary) != subject.conversation_title(experience)
    assert PROFILE.experience[0].id in subject.conversation_title(experience)


def test_instruction_is_capped_at_300_characters(settings: Settings) -> None:
    subject = editor(settings)
    validated(subject, payload(instruction="x" * 300))
    validated(subject, payload(instruction=None))
    with pytest.raises(ValidationError):
        validated(subject, payload(instruction="x" * 301))


def test_input_kind_and_version_are_checked(settings: Settings) -> None:
    subject = editor(settings)
    with pytest.raises(ValidationError):
        validated(subject, payload(kind="screen"))
    with pytest.raises(ValidationError):
        validated(subject, payload(base_version="not-a-version"))
    with pytest.raises(ValidationError):
        validated(subject, payload({"type": "headline"}))


def test_base_version_is_the_store_version(settings: Settings) -> None:
    brief = validated(editor(settings), payload())
    assert isinstance(brief, RewriteInput)
    assert brief.base_version == VERSION
