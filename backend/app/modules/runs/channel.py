"""In-memory fan-out of a run's events; buffers all so a late subscriber replays from the start."""

import asyncio
import contextlib
from collections.abc import AsyncIterator

from app.agents.registry import AgentEvent


class RunChannel:
    def __init__(self) -> None:
        self._events: list[AgentEvent] = []
        self._closed = False
        self._cond = asyncio.Condition()

    async def publish(self, event: AgentEvent) -> None:
        async with self._cond:
            if self._closed:
                return
            self._events.append(event)
            self._cond.notify_all()

    async def close(self) -> None:
        async with self._cond:
            self._closed = True
            self._cond.notify_all()

    @property
    def closed(self) -> bool:
        return self._closed

    async def subscribe(
        self, idle_timeout: float | None = None
    ) -> AsyncIterator[AgentEvent | None]:
        """Yield every event from the start; yield `None` after `idle_timeout` seconds of silence.

        Leaving the iterator (client disconnect) only drops this subscription: it never touches
        the run that feeds the channel.
        """
        index = 0
        while True:
            async with self._cond:
                if index >= len(self._events) and not self._closed:
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self._cond.wait(), idle_timeout)
                batch = self._events[index:]
                closed = self._closed
            index += len(batch)
            if not batch and not closed:
                yield None
            for event in batch:
                yield event
            if closed:
                return
