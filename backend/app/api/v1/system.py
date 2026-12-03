"""Development-only diagnostics. Not registered when ENVIRONMENT=production."""

import asyncio
import json
from collections.abc import AsyncGenerator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/system", tags=["system"])

STREAM_EVENTS = 5
STREAM_INTERVAL_SECONDS = 1.0


async def _events() -> AsyncGenerator[str]:
    for n in range(1, STREAM_EVENTS + 1):
        yield f"data: {json.dumps({'n': n, 'total': STREAM_EVENTS})}\n\n"
        await asyncio.sleep(STREAM_INTERVAL_SECONDS)
    yield "event: done\ndata: {}\n\n"


@router.get("/stream-check")
async def stream_check() -> StreamingResponse:
    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
