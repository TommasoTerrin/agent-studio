"""AI rewrite proposals: start one `cv-editor` run in the administrator's hidden conversation.

Design decision 8: a proposal is an ordinary run, so debit, refund, the active-run guard and
restart recovery come from `RunService`. Nothing here writes the profile. The hidden conversation
is per administrator and per agent, created on first use; the conversation list never shows it.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.cv_editor.definition import AGENT_ID, InvalidTarget, has_target
from app.agents.cv_editor.schemas import Target
from app.agents.registry import AgentRegistry
from app.models.user import User
from app.modules.conversations.service import ConversationService
from app.modules.cv_editing.service import CvEditingService, conflict, require_editor
from app.modules.runs.schemas import SendMessageIn, UserMessageIn
from app.modules.runs.service import RunService, StartedRun


class ProposalService:
    """Validates the request against the live profile, then starts the rewrite run."""

    def __init__(
        self, editing: CvEditingService, session: AsyncSession, registry: AgentRegistry
    ) -> None:
        self._editing = editing
        self._session = session
        self._registry = registry

    async def start(
        self, user: User, target: Target, instruction: str | None, base_version: str
    ) -> StartedRun:
        """404/403 non-admin, 409 read-only or stale version, 422 unknown target, then start."""
        editing = self._editing
        require_editor(user, editing.store.current)
        snapshot = editing.refresh()
        editing.ensure_writable(snapshot)
        if snapshot.version != base_version:
            raise conflict(snapshot.version)
        if not has_target(snapshot.profile, target):
            raise InvalidTarget()
        agent = self._registry.get(AGENT_ID)
        conversation = await ConversationService(self._session).get_or_create_for_agent(
            user.id, AGENT_ID
        )
        brief: dict[str, object] = {
            "kind": "rewrite",
            "target": target.model_dump(mode="json"),
            "instruction": instruction,
            "base_version": snapshot.version,
        }
        # The run's brief is authoritative; the message text is what the hidden thread shows.
        text = agent.conversation_title(agent.input_model.model_validate(brief))
        payload = SendMessageIn(
            message=UserMessageIn(role="user", parts=[{"type": "text", "text": text}]),
            input=brief,
        )
        return await RunService(self._session, self._registry).start(user, conversation.id, payload)
