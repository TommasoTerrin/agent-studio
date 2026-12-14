"""Drive the ASGI app directly so a streaming response can be read incrementally and the client
can disconnect mid-stream (httpx's ASGITransport buffers the whole body before returning)."""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI

from tests.integration.conftest import ORIGIN
from tests.integration.runs_helpers import payload


@dataclass
class OpenStream:
    status: int
    headers: dict[str, str]
    _queue: "asyncio.Queue[bytes | None]"
    _disconnect: asyncio.Event
    _task: "asyncio.Task[None]"
    body: bytearray = field(default_factory=bytearray)

    async def next_frame(self, within: float = 30) -> str | None:
        """The next SSE frame, or None once the response has ended."""
        while b"\n\n" not in self.body:
            chunk = await asyncio.wait_for(self._queue.get(), within)
            if chunk is None:
                return None
            self.body.extend(chunk)
        frame, _, rest = bytes(self.body).partition(b"\n\n")
        self.body = bytearray(rest)
        return frame.decode()

    async def read_all(self, within: float = 30) -> list[str]:
        frames: list[str] = []
        while (frame := await self.next_frame(within)) is not None:
            frames.append(frame)
        return frames

    async def read_text(self, within: float = 30) -> str:
        """The whole remaining body as text (for non-streaming responses such as problem+json)."""
        while (chunk := await asyncio.wait_for(self._queue.get(), within)) is not None:
            self.body.extend(chunk)
        return bytes(self.body).decode()

    async def disconnect(self) -> None:
        """The client goes away: the app gets `http.disconnect` and its response task ends."""
        self._disconnect.set()
        await asyncio.wait_for(self._task, 30)


async def open_stream(
    app: FastAPI,
    client: httpx.AsyncClient,
    conversation_id: str,
    body: dict[str, Any] | None = None,
) -> OpenStream:
    """POST an input and return once the response headers are known; the body streams on demand."""
    raw = json.dumps(body or payload()).encode()
    cookie = "; ".join(f"{c.name}={c.value}" for c in client.cookies.jar)
    headers = [
        (b"host", b"test"),
        (b"origin", ORIGIN.encode()),
        (b"content-type", b"application/json"),
        (b"content-length", str(len(raw)).encode()),
        (b"cookie", cookie.encode()),
    ]
    path = f"/api/v1/conversations/{conversation_id}/messages"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "client": ("testclient", 50000),
        "server": ("test", 80),
    }
    queue: asyncio.Queue[bytes | None] = asyncio.Queue()
    started: asyncio.Future[tuple[int, dict[str, str]]] = asyncio.get_running_loop().create_future()
    disconnect = asyncio.Event()
    request_sent = False

    async def receive() -> dict[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": raw, "more_body": False}
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            started.set_result(
                (
                    message["status"],
                    {k.decode().lower(): v.decode() for k, v in message["headers"]},
                )
            )
        elif message["type"] == "http.response.body":
            if message.get("body"):
                await queue.put(message["body"])
            if not message.get("more_body", False):
                await queue.put(None)

    async def run() -> None:
        try:
            await app(scope, receive, send)  # pyright: ignore[reportArgumentType]
        finally:
            await queue.put(None)

    task = asyncio.create_task(run())
    status, response_headers = await asyncio.wait_for(started, 30)
    return OpenStream(status, response_headers, queue, disconnect, task)
