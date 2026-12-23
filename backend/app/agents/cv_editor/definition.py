"""The cv-editor agent: one AI rewrite proposal for one item of the editable profile.

Design decision 8. The agent holds the store, never a profile: a run reads `store.current` once,
at the start of `execute`. The proposal is `run.output`; nothing here ever writes the profile.
"""

from collections.abc import Mapping

from pydantic import BaseModel

from app.agents.cv_editor.agent import RewriteDeps
from app.agents.cv_editor.grounding import ground_rewrite
from app.agents.cv_editor.offline import make_test_rewrite
from app.agents.cv_editor.prompt import build_rewrite_prompt, target_view
from app.agents.cv_editor.runner import propose
from app.agents.cv_editor.schemas import (
    ExperienceTarget,
    ProjectTarget,
    RewriteInput,
    SummaryTarget,
    Target,
)
from app.agents.model_factory import build_model
from app.agents.registry import AgentEvent, AgentResult, AgentRunContext, DataPart
from app.core.errors import AppError
from app.core.settings import Settings
from app.profile.schema import Experience, Profile, Project
from app.profile.store import LoadedProfile, ProfileStore

AGENT_ID = "cv-editor"


class InvalidTarget(AppError):
    """The rewrite target is not an item of the profile the run is based on (422)."""

    def __init__(self, detail: str = "The target item is not in the current profile.") -> None:
        super().__init__("invalid_target", 422, "Invalid target", detail)


def target_item(profile: Profile, target: Target) -> Experience | Project | None:
    """The experience or project a target names; None for the summary and for a missing id."""
    if isinstance(target, ExperienceTarget):
        return next((item for item in profile.experience if item.id == target.id), None)
    if isinstance(target, ProjectTarget):
        return next((item for item in profile.projects if item.id == target.id), None)
    return None


def has_target(profile: Profile, target: Target) -> bool:
    """Whether `target` names something the profile has: the summary always exists."""
    if isinstance(target, SummaryTarget):
        return True
    return target_item(profile, target) is not None


class CvEditorAgent:
    id = AGENT_ID
    name = "CV Editor"
    description = "Proposes a rewrite of one summary, experience or project of the profile."
    cost_unit_size = 1

    def __init__(self, settings: Settings, store: ProfileStore) -> None:
        self._store = store
        self.credit_cost = settings.credits_cv_edit_cost

    @property
    def input_model(self) -> type[RewriteInput]:
        return RewriteInput

    @property
    def action_costs(self) -> Mapping[str, int]:
        return {}

    def credit_cost_for(self, input: BaseModel) -> int:
        return self.credit_cost

    def source_run_id(self, input: BaseModel) -> None:
        """A rewrite is based on the profile file, never on an earlier run."""
        return None

    def check_source(self, input: BaseModel, source: object) -> None:
        return None

    def check_input(self, input: BaseModel) -> None:
        """422 `invalid_target` unless the target exists in the profile as it is now."""
        if not has_target(self._store.current.profile, _rewrite(input).target):
            raise InvalidTarget()

    def requires_admin(self, input: BaseModel) -> bool:
        return True

    def conversation_title(self, input: BaseModel) -> str:
        target = _rewrite(input).target
        if isinstance(target, (ExperienceTarget, ProjectTarget)):
            return f"CV rewrite · {target.id}"
        return "CV rewrite · summary"

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        # One snapshot for the whole run (design decision 1): a save that lands meanwhile is
        # seen by the next run only.
        snapshot: LoadedProfile = self._store.current
        rewrite = _rewrite(input)
        return await self._propose(rewrite, snapshot, ctx)

    async def _propose(
        self, rewrite: RewriteInput, snapshot: LoadedProfile, ctx: AgentRunContext
    ) -> AgentResult:
        settings = ctx.settings
        profile = snapshot.profile
        view = target_view(profile, rewrite.target)
        built = build_model(settings, make_test_rewrite)
        prompt = build_rewrite_prompt(profile, rewrite.target, rewrite.instruction)
        deps = RewriteDeps(
            allowed_ids=view.allowed_ids,
            limits=view.limits,
            source_text=view.source_text,
        )
        run = await propose(prompt, deps, built, settings.agent_timeout_seconds)
        proposal = ground_rewrite(
            run.output,
            snapshot.evidence_index,
            target=rewrite.target,
            # The version the admin started from: a save that landed meanwhile makes the
            # proposal outdated in the editor instead of silently relabelling it.
            base_version=rewrite.base_version,
            before=view.before,
            allowed_ids=view.allowed_ids,
        )
        summary = (
            f"Proposed rewrite of {self.conversation_title(rewrite)}: "
            f"{proposal.words} words. Review it, then accept, edit or reject it."
        )
        await ctx.emit(AgentEvent("progress", {"summary": summary}))
        return AgentResult(
            output=proposal,
            model_name=settings.agent_model,
            usage={**run.usage, "duration_ms": run.duration_ms},
            summary=summary,
            parts=[
                DataPart(
                    "rewrite-proposal",
                    {**proposal.model_dump(mode="json"), "run_id": ctx.run_id},
                )
            ],
        )


def _rewrite(input: BaseModel) -> RewriteInput:
    if isinstance(input, RewriteInput):
        return input
    raise TypeError(f"unknown cv-editor input: {type(input).__name__}")
