"""The Job Screening agent wired into the registry: postings -> grounded, ranked report."""

import math
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from pydantic import BaseModel, RootModel, ValidationError

from app.agents.model_factory import build_model
from app.agents.registry import (
    AgentArtifact,
    AgentEvent,
    AgentExecutionError,
    AgentResult,
    AgentRunContext,
    DataPart,
    InvalidSourceRun,
    SourceRun,
)
from app.agents.screening.inputs import (
    RenderCvInputBase,
    ScreeningInputBase,
    TailorInput,
    agent_input_model,
)
from app.agents.screening.offline import make_test_analysis
from app.agents.screening.render import render_screening
from app.agents.screening.runner import analyse_postings
from app.agents.screening.schemas import GroundedPosting, ScreeningResult
from app.agents.screening.scoring import rank
from app.agents.screening.tailoring.agent import TailorDeps
from app.agents.screening.tailoring.grounding import ground_proposal
from app.agents.screening.tailoring.offline import make_test_proposal
from app.agents.screening.tailoring.prompt import build_tailor_prompt
from app.agents.screening.tailoring.runner import propose
from app.agents.screening.tailoring.schemas import SummaryProposal, TailoredCv
from app.core.settings import Settings
from app.profile.cv import render_cv
from app.profile.store import LoadedProfile, ProfileStore

AGENT_ID = "job-screening"
GROUP_SIZE = 3


class JobScreeningAgent:
    id = AGENT_ID
    name = "Job Screening"
    description = (
        "Screens one or more job postings against the candidate profile and ranks them in a "
        "grounded, printable report."
    )
    cost_unit_size = GROUP_SIZE

    def __init__(self, settings: Settings, store: ProfileStore) -> None:
        # The agent holds the store, never a profile: a run reads ``store.current`` once, when it
        # starts, and finishes with that snapshot (design decision 1).
        self._store = store
        self._max_postings = settings.screening_max_postings
        self._tailor_cost = settings.credits_tailor_cost
        self.credit_cost = settings.credits_screening_group_cost
        self._input_model: type[RootModel[Any]] | None = None
        self._input_model_version: str | None = None

    @property
    def input_model(self) -> type[RootModel[Any]]:
        """The input union, rebuilt when the profile version changes (headline options move)."""
        snapshot = self._store.current
        if self._input_model is None or snapshot.version != self._input_model_version:
            self._input_model = agent_input_model(
                self._max_postings, snapshot.profile.headline_options
            )
            self._input_model_version = snapshot.version
        return self._input_model

    @property
    def action_costs(self) -> Mapping[str, int]:
        return {"tailor": self._tailor_cost, "render_cv": 0}

    def credit_cost_for(self, input: BaseModel) -> int:
        member = _unwrap(input)
        if isinstance(member, ScreeningInputBase):
            return self.credit_cost * math.ceil(len(member.postings) / self.cost_unit_size)
        if isinstance(member, TailorInput):
            return self._tailor_cost
        return 0

    def source_run_id(self, input: BaseModel) -> UUID | None:
        member = _unwrap(input)
        if isinstance(member, (TailorInput, RenderCvInputBase)):
            return member.source_run_id
        return None

    def check_source(self, input: BaseModel, source: SourceRun) -> None:
        member = _unwrap(input)
        if isinstance(member, TailorInput):
            try:
                self._tailor_source(member, source)
            except AgentExecutionError as exc:
                raise InvalidSourceRun(str(exc)) from exc
        elif isinstance(member, RenderCvInputBase):
            try:
                SummaryProposal.model_validate(source.output)
            except ValidationError as exc:
                raise InvalidSourceRun("The source run is not a summary proposal.") from exc

    def check_input(self, input: BaseModel) -> None:
        """No input-level rule beyond validation for screening inputs."""
        return None

    def requires_admin(self, input: BaseModel) -> bool:
        if not isinstance(_unwrap(input), RenderCvInputBase):
            return False
        metadata = self._store.current.profile.metadata
        return not (metadata.synthetic or metadata.public)

    def conversation_title(self, input: BaseModel) -> str:
        member = _unwrap(input)
        if isinstance(member, TailorInput):
            return "Tailor CV"
        if isinstance(member, RenderCvInputBase):
            return "Create CV"
        postings = member.postings
        label = postings[0].label.strip()
        if label:
            more = f" (+{len(postings) - 1} more)" if len(postings) > 1 else ""
            return f"Screening · {label}{more}"
        suffix = "" if len(postings) == 1 else "s"
        return f"Screening · {len(postings)} posting{suffix}"

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        # One snapshot for the whole run: a save that lands meanwhile is seen by the next run only.
        snapshot = self._store.current
        member = _unwrap(input)
        if isinstance(member, TailorInput):
            return await self._tailor(member, ctx, snapshot)
        if isinstance(member, RenderCvInputBase):
            return await self._render_cv(member, ctx, snapshot)
        return await self._screen(member, ctx, snapshot)

    async def _tailor(
        self, tailor: TailorInput, ctx: AgentRunContext, snapshot: LoadedProfile
    ) -> AgentResult:
        source = ctx.source
        if source is None:
            raise AgentExecutionError(
                "invalid_source_run", "The source run is no longer available."
            )
        screening_input, posting = self._tailor_source(tailor, source)
        settings = ctx.settings
        profile = snapshot.profile
        index = snapshot.evidence_index
        built = build_model(settings, lambda prompt: make_test_proposal(profile, index, prompt))
        prompt = build_tailor_prompt(
            profile,
            screening_input.context,
            screening_input.postings[tailor.posting_index - 1].text,
            posting.requirements,
        )
        deps = TailorDeps(
            index=index,
            requirement_count=len(posting.requirements),
            headline_options=list(profile.headline_options),
        )
        run = await propose(prompt, deps, built, settings.agent_timeout_seconds)
        proposal = ground_proposal(
            run.output,
            index,
            source_run_id=source.run_id,
            posting_index=posting.index,
            posting=posting,
            headline_options=list(profile.headline_options),
        )
        summary = (
            f"Proposed summary for {posting.name}: {proposal.word_count} words. "
            "Review it below, edit it if needed, then create the CV."
        )
        await ctx.emit(AgentEvent("progress", {"summary": summary}))
        return AgentResult(
            output=proposal,
            model_name=settings.agent_model,
            usage={**run.usage, "duration_ms": run.duration_ms},
            summary=summary,
            parts=[
                DataPart(
                    "summary-proposal",
                    {**proposal.model_dump(mode="json"), "run_id": ctx.run_id},
                )
            ],
        )

    def _tailor_source(
        self, tailor: TailorInput, source: SourceRun
    ) -> tuple[ScreeningInputBase, GroundedPosting]:
        """Re-validate the screening source and pick the grounded posting `posting_index`."""
        try:
            screening_input = ScreeningInputBase.model_validate(source.input)
            screening_result = ScreeningResult.model_validate(source.output)
        except ValidationError as exc:
            raise AgentExecutionError(
                "invalid_source_run", "The source run is not a screening."
            ) from exc
        if not 1 <= tailor.posting_index <= len(screening_input.postings):
            raise AgentExecutionError(
                "invalid_source_run", "The source screening has no such posting."
            )
        posting = next(
            (item for item in screening_result.postings if item.index == tailor.posting_index),
            None,
        )
        if posting is None:
            raise AgentExecutionError(
                "invalid_source_run", "The source screening has no such posting."
            )
        return screening_input, posting

    async def _render_cv(
        self, render_input: RenderCvInputBase, ctx: AgentRunContext, snapshot: LoadedProfile
    ) -> AgentResult:
        started = time.monotonic()
        source = ctx.source
        if source is None:
            raise AgentExecutionError(
                "invalid_source_run", "The source run is no longer available."
            )
        try:
            proposal = SummaryProposal.model_validate(source.output)
        except ValidationError as exc:
            raise AgentExecutionError(
                "invalid_source_run", "The source run is not a summary proposal."
            ) from exc
        html = render_cv(
            snapshot.profile,
            snapshot.cv_assets,
            summary=render_input.summary,
            headline=render_input.headline,
            version=snapshot.version,
        )
        generated_on = datetime.now(UTC).date()
        name = proposal.posting_name
        summary = f"Tailored CV for {name} is ready."
        await ctx.emit(AgentEvent("progress", {"summary": summary}))
        return AgentResult(
            output=TailoredCv(
                source_run_id=source.run_id,
                posting_index=proposal.posting_index,
                posting_name=name,
                headline=render_input.headline,
                summary=render_input.summary,
            ),
            model_name="none",
            usage={"duration_ms": int((time.monotonic() - started) * 1000)},
            summary=summary,
            artifact=AgentArtifact(
                data=html.encode("utf-8"),
                mime="text/html",
                title=f"CV · {name}",
                filename_hint=f"cv {name} {generated_on.isoformat()}",
            ),
        )

    async def _screen(
        self, screening_input: ScreeningInputBase, ctx: AgentRunContext, snapshot: LoadedProfile
    ) -> AgentResult:
        settings = ctx.settings
        profile = snapshot.profile
        index = snapshot.evidence_index
        built = build_model(settings, lambda prompt: make_test_analysis(profile, prompt))
        progress: list[str] = []

        async def emit(event: AgentEvent) -> None:
            if event.type == "progress":
                progress.append(str(event.data.get("summary", "")))
            await ctx.emit(event)

        run = await analyse_postings(
            screening_input,
            profile,
            index,
            built,
            settings.agent_timeout_seconds,
            emit,
        )
        ranked = rank(run.postings)
        # Progress lines already end with a blank line, so the ranking starts its own paragraph.
        summary = (progress[-1] if progress else "") + _ranked_lines(ranked)
        await ctx.emit(AgentEvent("progress", {"summary": summary}))
        await ctx.emit(AgentEvent("rendering"))
        generated_on = datetime.now(UTC).date()
        html = render_screening(ranked, profile, index, screening_input.context, generated_on)
        count = len(ranked)
        plural = "s" if count != 1 else ""
        return AgentResult(
            output=ScreeningResult(postings=ranked),
            model_name=settings.agent_model,
            usage={**run.usage, "duration_ms": run.duration_ms},
            summary=summary,
            artifact=AgentArtifact(
                data=html.encode("utf-8"),
                mime="text/html",
                title=f"Job screening · {count} posting{plural}",
                filename_hint=f"screening-{count}-postings-{generated_on.isoformat()}",
            ),
            parts=[
                DataPart(
                    "screening",
                    {
                        "run_id": ctx.run_id,
                        "postings": [
                            {
                                "index": posting.index,
                                "name": posting.name,
                                "score": posting.score,
                                "rank": posting.rank,
                            }
                            for posting in ranked
                        ],
                    },
                )
            ],
        )


InputKind = ScreeningInputBase | TailorInput | RenderCvInputBase


def _unwrap(input: BaseModel) -> InputKind:
    """The validated member of the agent input union (accepts the RootModel or the member)."""
    member: object = cast(RootModel[object], input).root if isinstance(input, RootModel) else input
    if isinstance(member, (ScreeningInputBase, TailorInput, RenderCvInputBase)):
        return member
    raise TypeError(f"unknown agent input: {type(member).__name__}")


def _ranked_lines(postings: list[GroundedPosting]) -> str:
    lines: list[str] = []
    for posting in postings:
        line = f"{posting.rank}. {posting.name} — {posting.score}/100"
        missing = len(posting.missing_must_haves)
        if missing:
            suffix = "must-have" if missing == 1 else "must-haves"
            line += f" ({missing} missing {suffix})"
        lines.append(line)
    return "\n".join(lines)
