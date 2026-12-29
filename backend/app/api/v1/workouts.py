import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response

from app.api.deps import CurrentUser, SessionDep
from app.modules.workouts.insights import InsightsService
from app.modules.workouts.schemas import (
    DraftOut,
    InsightsOut,
    PlanOut,
    SavedStateOut,
    SavePlanIn,
    WorkoutListOut,
)
from app.modules.workouts.service import WorkoutService

router = APIRouter(prefix="/workouts", tags=["workouts"])


@router.post("", status_code=201)
async def save_plan(
    body: SavePlanIn, response: Response, user: CurrentUser, session: SessionDep
) -> PlanOut:
    """Save a confirmed draft as a plan: free, no model call, idempotent per draft run."""
    plan, created = await WorkoutService(session).save(user.id, body.draft_run_id, body.plan)
    await session.commit()
    if not created:
        response.status_code = 200
    return PlanOut.of(plan)


@router.get("", response_model=None)
async def get_workouts(
    user: CurrentUser,
    session: SessionDep,
    source_run_id: Annotated[uuid.UUID | None, Query()] = None,
) -> WorkoutListOut | SavedStateOut:
    """The owner's plans and unsaved drafts; with `source_run_id`, that draft's saved state."""
    service = WorkoutService(session)
    if source_run_id is not None:
        plan = await service.saved_state(user.id, source_run_id)
        return SavedStateOut(saved=plan is not None, plan=PlanOut.of(plan) if plan else None)
    summaries = await service.plans_for_user(user.id)
    drafts = await service.drafts_for_user(user.id)
    return WorkoutListOut(
        plans=[
            PlanOut.of(
                summary.plan,
                last_session_at=summary.last_session_at,
                session_count=summary.session_count,
            )
            for summary in summaries
        ],
        drafts=[
            DraftOut(
                run_id=draft.run_id,
                conversation_id=draft.conversation_id,
                title=draft.title,
                created_at=draft.created_at,
            )
            for draft in drafts
        ],
    )


@router.get("/insights")
async def get_insights(user: CurrentUser, session: SessionDep) -> InsightsOut:
    """The owner's load progression, records, weekly frequency and adherence, computed now."""
    return await InsightsService(session).for_user(user.id)


@router.post("/{plan_id}/token")
async def regenerate_token(plan_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> PlanOut:
    """Replace the plan's tracker token: the old link answers 404, the sessions are kept."""
    service = WorkoutService(session)
    plan = await service.regenerate_token(user.id, plan_id)
    await session.commit()
    return PlanOut.of(plan)


@router.api_route("/{plan_id}", methods=["PUT", "PATCH"], include_in_schema=False)
async def plans_are_immutable(plan_id: uuid.UUID, user: CurrentUser) -> None:
    """A plan is never edited: changing it means drafting and saving a new one."""
    raise HTTPException(
        status_code=405,
        detail="Plans are immutable: draft and save a new plan instead.",
    )
