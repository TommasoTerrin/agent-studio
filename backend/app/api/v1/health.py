import asyncio
import logging

from fastapi import APIRouter, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.errors import ProblemResponse, problem

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])

DB_CHECK_TIMEOUT_SECONDS = 3.0


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", response_model=None)
async def ready(request: Request) -> dict[str, str] | ProblemResponse:
    engine: AsyncEngine = request.app.state.engine
    try:
        async with asyncio.timeout(DB_CHECK_TIMEOUT_SECONDS), engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        logger.warning("Readiness check failed: database unreachable", exc_info=True)
        return problem(
            503,
            "not_ready",
            "Service not ready",
            "The database check is failing.",
            checks={"database": "failing"},
        )
    return {"status": "ok"}
