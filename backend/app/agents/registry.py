"""Agent contract and registry. Adding an agent means a new package plus one `register` call."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel

from app.core.errors import AppError
from app.core.settings import Settings


class AgentNotFound(AppError):
    def __init__(self, agent_id: str) -> None:
        super().__init__("agent_not_found", 404, "Agent not found", f"Unknown agent: {agent_id}")


class AgentExecutionError(Exception):
    """A generation failed. `code` is a stable machine-readable error code."""

    def __init__(self, code: str, message: str | None = None) -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True, slots=True)
class AgentEvent:
    """A progress event emitted while an agent runs."""

    type: str
    data: dict[str, Any] = field(default_factory=dict[str, Any])


async def _no_emit(_event: AgentEvent) -> None:
    return None


@dataclass(frozen=True, slots=True)
class AgentRunContext:
    run_id: str
    settings: Settings
    # Without a subscriber `emit` is a no-op.
    emit: Callable[[AgentEvent], Awaitable[None]] = _no_emit


@dataclass(frozen=True, slots=True)
class AgentResult:
    output: BaseModel
    artifact_bytes: bytes
    artifact_mime: str
    artifact_title: str
    model_name: str
    usage: dict[str, int] = field(default_factory=dict[str, int])
    # Plain-text answer shown in the chat next to the artifact card.
    summary: str = ""
    # Download filename stem (the artifact service slugs it and appends `.html`).
    filename_hint: str = ""


@runtime_checkable
class AgentDefinition(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def name(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def credit_cost(self) -> int: ...

    @property
    def cost_unit_size(self) -> int: ...

    @property
    def input_model(self) -> type[BaseModel]: ...

    def credit_cost_for(self, input: BaseModel) -> int:
        """Exact debit for this validated input (input-dependent costs override this)."""
        ...

    def conversation_title(self, input: BaseModel) -> str:
        """Title for the conversation, derived from the first input."""
        ...

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult: ...


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, AgentDefinition] = {}

    def register(self, agent: AgentDefinition) -> None:
        if agent.id in self._agents:
            raise ValueError(f"agent already registered: {agent.id}")
        self._agents[agent.id] = agent

    def get(self, agent_id: str) -> AgentDefinition:
        try:
            return self._agents[agent_id]
        except KeyError:
            raise AgentNotFound(agent_id) from None

    def all(self) -> list[AgentDefinition]:
        return list(self._agents.values())
