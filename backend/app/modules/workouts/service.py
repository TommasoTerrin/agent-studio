"""Workout plans: saving a confirmed draft, the owner's plans and their tracker links.

The caller owns the transaction.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.registry import InvalidSourceRun
from app.agents.workout.missing import compute_missing, name_key
from app.agents.workout.schemas import ExerciseDraft, WorkoutDraft
from app.core.errors import NotFoundError
from app.models.chat import AgentRun
from app.models.workout import WorkoutExercise, WorkoutPlan, WorkoutSession
from app.modules.workouts.schemas import SavedPlanIn

AGENT_ID = "workout"
DRAFT_KIND = "draft"
TOKEN_BYTES = 32
DRAFTS_LIMIT = 50


@dataclass(frozen=True, slots=True)
class PlanSummary:
    plan: WorkoutPlan
    last_session_at: datetime | None
    session_count: int


@dataclass(frozen=True, slots=True)
class DraftEntry:
    run_id: uuid.UUID
    conversation_id: uuid.UUID
    title: str
    created_at: datetime


def new_token() -> str:
    """A tracker token: 256 random bits, base64url, carrying no owner or plan id."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def _problem(loc: tuple[str | int, ...], msg: str, kind: str) -> dict[str, Any]:
    return {"loc": loc, "msg": msg, "type": kind}


def _plan_errors(plan: SavedPlanIn, draft: WorkoutDraft) -> list[dict[str, Any]]:
    """Structural mismatches with the draft and values still missing, each naming its field."""
    errors: list[dict[str, Any]] = []
    if len(plan.exercises) != len(draft.exercises):
        errors.append(
            _problem(
                ("body", "plan", "exercises"),
                "the plan must have the same number of exercises as the draft",
                "structure_mismatch",
            )
        )
    else:
        for index, (submitted, drafted) in enumerate(
            zip(plan.exercises, draft.exercises, strict=True)
        ):
            if submitted.kind != drafted.kind:
                errors.append(
                    _problem(
                        ("body", "plan", "exercises", index, "kind"),
                        f"the draft has a {drafted.kind} exercise at this position",
                        "structure_mismatch",
                    )
                )
    submitted_draft = WorkoutDraft(title=plan.title, exercises=plan.exercises, remarks=[])
    for missing in compute_missing(submitted_draft):
        errors.append(
            _problem(
                ("body", "plan", "exercises", missing.exercise, missing.field),
                "Value required",
                "missing",
            )
        )
    return errors


def _load(exercise: float | None) -> Decimal | None:
    return None if exercise is None else Decimal(str(exercise))


def _exercise_row(position: int, exercise: ExerciseDraft) -> WorkoutExercise:
    return WorkoutExercise(
        position=position,
        name=exercise.name,
        name_key=name_key(exercise.name),
        notes=exercise.notes,
        kind=exercise.kind,
        sets=exercise.sets,
        reps_min=exercise.reps_min,
        reps_max=exercise.reps_max,
        seconds=exercise.seconds,
        load_kg=_load(exercise.load_kg),
        rest_s=exercise.rest_s,
    )


class WorkoutService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(
        self, user_id: uuid.UUID, draft_run_id: uuid.UUID, plan: SavedPlanIn
    ) -> tuple[WorkoutPlan, bool]:
        """Create the plan of a succeeded draft run; returns `(plan, created)`.

        A plan already saved from that run is returned unchanged with `created = False`.
        """
        run = await self._draft_run(user_id, draft_run_id)
        existing = await self.plan_of_run(run.id)
        if existing is not None:
            return existing, False
        errors = _plan_errors(plan, _draft_of(run))
        if errors:
            raise RequestValidationError(errors)
        source_run_id = run.id
        plan_row = WorkoutPlan(
            user_id=user_id, source_run_id=source_run_id, title=plan.title, token=new_token()
        )
        plan_row.exercises = [
            _exercise_row(position, exercise)
            for position, exercise in enumerate(plan.exercises, start=1)
        ]
        self.session.add(plan_row)
        try:
            await self.session.flush()
        except IntegrityError:
            # A concurrent save of the same draft won the unique constraint: return its plan.
            await self.session.rollback()
            existing = await self.plan_of_run(source_run_id)
            if existing is None:
                raise
            return existing, False
        await self.session.refresh(plan_row, ["created_at"])
        return plan_row, True

    async def plan_of_run(self, run_id: uuid.UUID) -> WorkoutPlan | None:
        statement = (
            select(WorkoutPlan)
            .where(WorkoutPlan.source_run_id == run_id)
            .options(selectinload(WorkoutPlan.exercises))
        )
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def saved_state(self, user_id: uuid.UUID, run_id: uuid.UUID) -> WorkoutPlan | None:
        """The plan saved from the caller's draft run, or `None` when it is still unsaved."""
        run = await self._draft_run(user_id, run_id)
        return await self.plan_of_run(run.id)

    async def get_owned(self, user_id: uuid.UUID, plan_id: uuid.UUID) -> WorkoutPlan:
        """The caller's plan with its exercises; another user's (or a missing) one is a 404."""
        statement = (
            select(WorkoutPlan)
            .where(WorkoutPlan.id == plan_id, WorkoutPlan.user_id == user_id)
            .options(selectinload(WorkoutPlan.exercises))
        )
        plan = (await self.session.execute(statement)).scalar_one_or_none()
        if plan is None:
            raise NotFoundError(title="Plan not found")
        return plan

    async def regenerate_token(self, user_id: uuid.UUID, plan_id: uuid.UUID) -> WorkoutPlan:
        """Replace the tracker token in place: the old link stops working, the sessions stay."""
        plan = await self.get_owned(user_id, plan_id)
        plan.token = new_token()
        await self.session.flush()
        return plan

    async def plans_for_user(self, user_id: uuid.UUID) -> list[PlanSummary]:
        completed = WorkoutSession.status == "completed"
        statement = (
            select(
                WorkoutPlan,
                func.count(WorkoutSession.id),
                func.max(WorkoutSession.ended_at),
            )
            .outerjoin(
                WorkoutSession,
                (WorkoutSession.plan_id == WorkoutPlan.id) & completed,
            )
            .where(WorkoutPlan.user_id == user_id)
            .group_by(WorkoutPlan.id)
            .options(selectinload(WorkoutPlan.exercises))
            .order_by(WorkoutPlan.created_at.desc(), WorkoutPlan.id.desc())
        )
        rows = (await self.session.execute(statement)).all()
        return [
            PlanSummary(plan=plan, last_session_at=last_session_at, session_count=count)
            for plan, count, last_session_at in rows
        ]

    async def drafts_for_user(self, user_id: uuid.UUID) -> list[DraftEntry]:
        """Succeeded workout draft runs without a plan, newest first, one per conversation."""
        statement = (
            select(AgentRun)
            .outerjoin(WorkoutPlan, WorkoutPlan.source_run_id == AgentRun.id)
            .where(
                AgentRun.user_id == user_id,
                AgentRun.agent_id == AGENT_ID,
                AgentRun.status == "succeeded",
                WorkoutPlan.id.is_(None),
            )
            .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
            .limit(DRAFTS_LIMIT)
        )
        entries: list[DraftEntry] = []
        seen: set[uuid.UUID] = set()
        for run in (await self.session.execute(statement)).scalars():
            if run.conversation_id in seen:
                continue
            seen.add(run.conversation_id)
            entries.append(
                DraftEntry(
                    run_id=run.id,
                    conversation_id=run.conversation_id,
                    title=_draft_title(run),
                    created_at=run.created_at,
                )
            )
        return entries

    async def _draft_run(self, user_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun:
        """The caller's succeeded workout draft run; anything else is 404 or 422."""
        run = (
            await self.session.execute(
                select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user_id)
            )
        ).scalar_one_or_none()
        if run is None:
            raise NotFoundError(title="Draft not found")
        stored_input = run.input
        is_draft = (
            run.agent_id == AGENT_ID
            and run.status == "succeeded"
            and stored_input.get("kind", DRAFT_KIND) == DRAFT_KIND
        )
        if not is_draft:
            raise InvalidSourceRun("The source run is not a succeeded workout draft.")
        return run


def _draft_of(run: AgentRun) -> WorkoutDraft:
    try:
        return WorkoutDraft.model_validate(run.output)
    except ValidationError as exc:
        raise InvalidSourceRun("The draft run has no readable draft.") from exc


def _draft_title(run: AgentRun) -> str:
    stored = run.output if isinstance(run.output, dict) else {}
    title = stored.get("title")
    return title if isinstance(title, str) and title.strip() else "Workout"
