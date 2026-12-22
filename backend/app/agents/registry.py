"""Agent contract and registry. Adding an agent means a new package plus one `register` call."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from pydantic import BaseModel

from app.core.errors import AppError
from app.core.settings import Settings

# Agents that run but are not offered for chat: no catalogue entry and no conversation list item
# (design decision 8: the cv-editor's conversation is hidden).
HIDDEN_AGENTS: frozenset[str] = frozenset({"cv-editor"})


class AgentNotFound(AppError):
    def __init__(self, agent_id: str) -> None:
        super().__init__("agent_not_found", 404, "Agent not found", f"Unknown agent: {agent_id}")


class InvalidSourceRun(AppError):
    """The input names a source run that succeeded but is not usable by this agent."""

    def __init__(self, detail: str | None = None) -> None:
        super().__init__("invalid_source_run", 422, "Invalid source run", detail)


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
class SourceRun:
    """An earlier succeeded run of the same conversation and owner, loaded by the modules."""

    run_id: str
    input: dict[str, Any]
    output: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AgentArtifact:
    """The document an agent produced, stored and served through the run."""

    data: bytes
    mime: str
    title: str
    # Download filename stem (the artifact service slugs it and appends `.html`).
    filename_hint: str = ""


@dataclass(frozen=True, slots=True)
class DataPart:
    """Extra message data, persisted and streamed as `{"type": f"data-{name}", "data": ...}`."""

    name: str
    data: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AgentRunContext:
    run_id: str
    settings: Settings
    # Without a subscriber `emit` is a no-op.
    emit: Callable[[AgentEvent], Awaitable[None]] = _no_emit
    # The run this run's input references as its source, when it has one.
    source: SourceRun | None = None


@dataclass(frozen=True, slots=True)
class AgentResult:
    output: BaseModel
    model_name: str
    usage: dict[str, int] = field(default_factory=dict[str, int])
    # Plain-text answer shown in the chat next to the artifact card or proposal card.
    summary: str = ""
    # None when the agent produced no document (e.g. a tailor run).
    artifact: AgentArtifact | None = None
    parts: list[DataPart] = field(default_factory=list[DataPart])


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
    def action_costs(self) -> Mapping[str, int]:
        """Fixed cost of each additional action this agent supports (empty when none)."""
        ...

    @property
    def input_model(self) -> type[BaseModel]: ...

    def credit_cost_for(self, input: BaseModel) -> int:
        """Exact debit for this validated input (input-dependent costs override this)."""
        ...

    def source_run_id(self, input: BaseModel) -> UUID | None:
        """The earlier run this validated input references as its source, if any."""
        ...

    def check_source(self, input: BaseModel, source: SourceRun) -> None:
        """Raise `InvalidSourceRun` when `source` is not a usable source for `input`."""
        ...

    def check_input(self, input: BaseModel) -> None:
        """Raise an `AppError` (422) when the validated input is not acceptable right now."""
        ...

    def requires_admin(self, input: BaseModel) -> bool:
        """Whether only administrators may submit this validated input."""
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
