from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, SessionDep
from app.modules.workouts.schemas import PlanOut, SavePlanIn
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
