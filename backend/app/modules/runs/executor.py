"""Runs agents in background tasks, decoupled from the HTTP request (ADR 0005).

The task publishes events to a per-run channel and always finalises the run: success persists
the artifact and message, any failure marks the run failed and refunds the credit.
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.registry import (
    AgentEvent,
    AgentExecutionError,
    AgentRegistry,
    AgentResult,
    AgentRunContext,
    SourceRun,
)
from app.core.settings import Settings
from app.models.chat import AgentRun
from app.modules.artifacts.storage import ArtifactStorage
from app.modules.runs.channel import RunChannel
from app.modules.runs.service import INTERRUPTED_CODE, Completed, RunService, artifact_part

logger = logging.getLogger(__name__)

TIMEOUT_GRACE_SECONDS = 15
UNEXPECTED_CODE = "agent_unexpected_error"
PERSISTENCE_CODE = "agent_persistence_error"


class RunExecutor:
    FAIL_RETRY_DELAYS: tuple[float, ...] = (0.5, 2.0)

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        registry: AgentRegistry,
        storage: ArtifactStorage,
        settings: Settings,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._registry = registry
        self._storage = storage
        self._settings = settings
        self._channels: dict[uuid.UUID, RunChannel] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    def launch(self, run_id: uuid.UUID) -> RunChannel:
        """Start the run in the background and return its channel (events replay from the start)."""
        channel = RunChannel()
        self._channels[run_id] = channel
        task = asyncio.create_task(self._run(run_id, channel))
        self._tasks.add(task)  # strong reference: the loop only keeps weak ones
        task.add_done_callback(self._tasks.discard)
        return channel

    def channel(self, run_id: uuid.UUID) -> RunChannel | None:
        return self._channels.get(run_id)

    async def wait_idle(self) -> None:
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def shutdown(self) -> None:
        """Cancel in-flight runs; each one finalises as failed + refunded before it ends."""
        for task in list(self._tasks):
            task.cancel()
        await self.wait_idle()

    async def _run(self, run_id: uuid.UUID, channel: RunChannel) -> None:
        try:
            await channel.publish(AgentEvent("status", {"status": "running"}))
            try:
                result = await self._execute(run_id, channel.publish)
            except AgentExecutionError as exc:
                await self._fail(run_id, channel, exc.code, str(exc))
            except TimeoutError:
                await self._fail(run_id, channel, "agent_timeout", "The generation timed out.")
            except asyncio.CancelledError:
                await asyncio.shield(
                    self._fail(
                        run_id, channel, INTERRUPTED_CODE, "The run was interrupted by a shutdown."
                    )
                )
                raise
            except Exception:
                # Never log the exception text: it may carry brief or model content.
                logger.error("Run %s failed unexpectedly", run_id, exc_info=False)
                await self._fail(run_id, channel, UNEXPECTED_CODE, "The run failed unexpectedly.")
            else:
                await asyncio.shield(self._succeed(run_id, channel, result))
        finally:
            await channel.close()
            self._channels.pop(run_id, None)

    async def _execute(
        self, run_id: uuid.UUID, emit: Callable[[AgentEvent], Awaitable[None]]
    ) -> AgentResult:
        async with self._sessionmaker() as session:
            run = await session.get(AgentRun, run_id)
            if run is None:  # pragma: no cover - the run is committed before launch
                raise AgentExecutionError(UNEXPECTED_CODE, "The run does not exist.")
            agent = self._registry.get(run.agent_id)
            run_input: dict[str, Any] = run.input
            user_id = run.user_id
        brief = agent.input_model.model_validate(run_input)
        source = await self._load_source(user_id, agent.source_run_id(brief))
        ctx = AgentRunContext(run_id=str(run_id), settings=self._settings, emit=emit, source=source)
        async with asyncio.timeout(self._settings.agent_timeout_seconds + TIMEOUT_GRACE_SECONDS):
            return await agent.execute(brief, ctx)

    async def _load_source(
        self, user_id: uuid.UUID, source_run_id: uuid.UUID | None
    ) -> SourceRun | None:
        """Load the run the input references; a source that vanished fails the run."""
        if source_run_id is None:
            return None
        async with self._sessionmaker() as session:
            source = (
                await session.execute(
                    select(AgentRun).where(
                        AgentRun.id == source_run_id, AgentRun.user_id == user_id
                    )
                )
            ).scalar_one_or_none()
        if source is None or source.output is None:
            raise AgentExecutionError(
                "invalid_source_run", "The source run is no longer available."
            )
        return SourceRun(run_id=str(source.id), input=source.input, output=source.output)

    async def _succeed(self, run_id: uuid.UUID, channel: RunChannel, result: AgentResult) -> None:
        completed: Completed | None = None
        try:
            async with self._sessionmaker() as session:
                completed = await RunService(session, self._registry).complete_success(
                    run_id, result, self._storage
                )
                await session.commit()
        except Exception:
            logger.error("Persisting the result of run %s failed", run_id, exc_info=False)
            if completed is not None and completed.artifact is not None:
                # e.g. the commit failed: the row is gone, drop the file
                with contextlib.suppress(OSError):
                    await asyncio.to_thread(self._storage.delete, completed.artifact.storage_key)
            await self._fail(run_id, channel, PERSISTENCE_CODE, "The result could not be saved.")
            return
        if completed is None:  # already finalised elsewhere (recovery): nothing to announce
            return
        await channel.publish(AgentEvent("status", {"status": "succeeded"}))
        for part in completed.parts:
            await channel.publish(AgentEvent("part", part))
        if completed.artifact is not None:
            await channel.publish(AgentEvent("artifact", artifact_part(completed.artifact)))

    async def _fail(self, run_id: uuid.UUID, channel: RunChannel, code: str, message: str) -> None:
        # A transient database error must not leave the run active (blocking the user with 409
        # and holding the credit until the next restart), so the refund is retried.
        refunded = False
        charged = True
        for delay in (*self.FAIL_RETRY_DELAYS, None):
            try:
                async with self._sessionmaker() as session:
                    failed = await RunService(session, self._registry).fail(run_id, code, message)
                    await session.commit()
                refunded = True
                if failed is not None:
                    charged = failed.charged
                break
            except Exception:
                logger.error("Failing run %s could not be persisted", run_id, exc_info=False)
                if delay is None:
                    break  # left active: startup recovery fails and refunds it
                await asyncio.sleep(delay)
        await channel.publish(AgentEvent("status", {"status": "failed"}))
        await channel.publish(
            AgentEvent(
                "error",
                {"code": code, "message": message, "refunded": refunded, "charged": charged},
            )
        )
