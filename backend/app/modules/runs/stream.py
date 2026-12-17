"""Encodes run events as AI SDK UI Message Stream v1 chunks (SSE `data:` frames).

Protocol upgrades touch only this module. Chunk shapes follow `ai@7`'s `UIMessageChunk`:
`start`, `start-step`, `text-start|delta|end`, `data-<name>`, `error`, `finish-step`, `finish`.
"""

import json
from collections.abc import AsyncIterator
from typing import Any

from app.agents.registry import AgentEvent
from app.modules.runs.channel import RunChannel
from app.modules.runs.texts import failure_text

Chunk = dict[str, Any]

STREAM_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
    "x-vercel-ai-ui-message-stream": "v1",
}
KEEPALIVE_SECONDS = 10.0
KEEPALIVE_FRAME = ": ping\n\n"
DONE_FRAME = "data: [DONE]\n\n"
_TEXT_ID = "text-1"


def sse(chunk: Chunk) -> str:
    return f"data: {json.dumps(chunk, separators=(',', ':'), ensure_ascii=False)}\n\n"


class StreamEncoder:
    """Turns run events into chunks. Text deltas come from diffing successive summaries."""

    def __init__(self, message_id: str, run_id: str) -> None:
        self._message_id = message_id
        self._run_id = run_id
        self._summary = ""
        self._text_open = False

    def start(self) -> list[Chunk]:
        return [{"type": "start", "messageId": self._message_id}, {"type": "start-step"}]

    def finish(self) -> list[Chunk]:
        return [*self._close_text(), {"type": "finish-step"}, {"type": "finish"}]

    def encode(self, event: AgentEvent) -> list[Chunk]:
        match event.type:
            case "status":
                return [*self._close_text(), self._run_part(str(event.data.get("status", "")))]
            case "rendering":
                return [*self._close_text(), self._run_part("rendering")]
            case "progress":
                return self._text_delta(str(event.data.get("summary") or ""))
            case "artifact":
                return [*self._close_text(), {"type": "data-artifact", "data": dict(event.data)}]
            case "part":
                return [
                    *self._close_text(),
                    {"type": str(event.data["type"]), "data": dict(event.data["data"])},
                ]
            case "error":
                text = failure_text(
                    str(event.data["message"]),
                    str(event.data["code"]),
                    refunded=bool(event.data.get("refunded", True)),
                    charged=bool(event.data.get("charged", True)),
                )
                return [*self._close_text(), {"type": "error", "errorText": text}]
            case _:
                return []

    def _run_part(self, status: str) -> Chunk:
        # A fixed `id` makes the client update one data part in place instead of adding new ones.
        return {"type": "data-run", "id": "run", "data": {"run_id": self._run_id, "status": status}}

    def _text_delta(self, summary: str) -> list[Chunk]:
        # Snapshots only ever grow; a revision that is not an extension cannot be un-sent.
        if not summary.startswith(self._summary) or summary == self._summary:
            return []
        delta = summary[len(self._summary) :]
        self._summary = summary
        chunks: list[Chunk] = []
        if not self._text_open:
            chunks.append({"type": "text-start", "id": _TEXT_ID})
            self._text_open = True
        chunks.append({"type": "text-delta", "id": _TEXT_ID, "delta": delta})
        return chunks

    def _close_text(self) -> list[Chunk]:
        if not self._text_open:
            return []
        self._text_open = False
        return [{"type": "text-end", "id": _TEXT_ID}]


async def sse_stream(
    channel: RunChannel,
    run_id: str,
    message_id: str,
    keepalive_seconds: float = KEEPALIVE_SECONDS,
) -> AsyncIterator[str]:
    """SSE frames for a run. Leaving the iterator only drops the subscription, never the run."""
    encoder = StreamEncoder(message_id, run_id)
    for chunk in encoder.start():
        yield sse(chunk)
    async for event in channel.subscribe(idle_timeout=keepalive_seconds):
        if event is None:
            yield KEEPALIVE_FRAME
            continue
        for chunk in encoder.encode(event):
            yield sse(chunk)
    for chunk in encoder.finish():
        yield sse(chunk)
    yield DONE_FRAME
