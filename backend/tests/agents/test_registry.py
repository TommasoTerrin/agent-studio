import uuid
from collections.abc import Mapping

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.agents.registry import (
    AgentArtifact,
    AgentNotFound,
    AgentRegistry,
    AgentResult,
    AgentRunContext,
    SourceRun,
)
from app.api.deps import get_current_user
from app.core.settings import Settings
from app.main import create_app

pytestmark = pytest.mark.unit


class EchoInput(BaseModel):
    text: str


class EchoAgent:
    id = "echo"
    name = "Echo"
    description = "Echoes text."
    credit_cost = 7
    cost_unit_size = 1
    input_model = EchoInput

    @property
    def action_costs(self) -> Mapping[str, int]:
        return {}

    def credit_cost_for(self, input: BaseModel) -> int:
        return self.credit_cost

    def conversation_title(self, input: BaseModel) -> str:
        return "Echo"

    def source_run_id(self, input: BaseModel) -> uuid.UUID | None:
        return None

    def check_source(self, input: BaseModel, source: SourceRun) -> None:
        return None

    def check_input(self, input: BaseModel) -> None:
        return None

    def requires_admin(self, input: BaseModel) -> bool:
        return False

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        assert isinstance(input, EchoInput)
        return AgentResult(
            output=input,
            model_name="none",
            summary=input.text,
            artifact=AgentArtifact(input.text.encode(), "text/plain", "Echo"),
        )


def client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def test_registry_get_unknown_raises_agent_not_found() -> None:
    with pytest.raises(AgentNotFound) as exc:
        AgentRegistry().get("does-not-exist")
    assert exc.value.code == "agent_not_found"
    assert exc.value.status == 404


def test_registry_rejects_duplicate_ids() -> None:
    registry = AgentRegistry()
    registry.register(EchoAgent())
    with pytest.raises(ValueError, match="echo"):
        registry.register(EchoAgent())


async def test_anonymous_listing_is_401(settings: Settings) -> None:
    async with client(create_app(settings)) as c:
        response = await c.get("/api/v1/agents")
    assert response.status_code == 401


async def test_listing_includes_registered_agents_without_other_changes(
    settings: Settings,
) -> None:
    app = create_app(settings)
    app.dependency_overrides[get_current_user] = lambda: object()
    app.state.agent_registry.register(EchoAgent())
    async with client(app) as c:
        response = await c.get("/api/v1/agents")
    assert response.status_code == 200
    by_id = {a["id"]: a for a in response.json()}
    assert by_id["echo"]["credit_cost"] == 7
    assert by_id["echo"]["cost_unit_size"] == 1
    assert by_id["echo"]["action_costs"] == {}
    assert by_id["echo"]["input_schema"]["properties"]["text"]["type"] == "string"


async def test_job_screening_is_listed_with_configured_cost(settings: Settings) -> None:
    s = settings.model_copy(
        update={
            "credits_screening_group_cost": 3,
            "screening_max_postings": 4,
            "credits_tailor_cost": 2,
        }
    )
    app = create_app(s)
    app.dependency_overrides[get_current_user] = lambda: object()
    async with client(app) as c:
        response = await c.get("/api/v1/agents")
    by_id = {a["id"]: a for a in response.json()}
    assert "prospect-generator" not in by_id
    screening = by_id["job-screening"]
    assert screening["credit_cost"] == 3
    assert screening["cost_unit_size"] == 3
    assert screening["action_costs"] == {"tailor": 2, "render_cv": 0}
    defs = screening["input_schema"]["$defs"]
    assert defs["ScreeningInput"]["properties"]["postings"]["maxItems"] == 4
    assert "TailorInput" in defs
    assert "RenderCvInput" in defs


async def test_job_screening_executes_offline(settings: Settings) -> None:
    app = create_app(settings)
    agent = app.state.agent_registry.get("job-screening")
    data = agent.input_model.model_validate(
        {
            "postings": [
                {
                    "text": ("We need a backend engineer with Python and PostgreSQL experience."),
                    "label": "Acme - Backend Engineer",
                }
            ]
        }
    )
    result = await agent.execute(data, AgentRunContext(run_id="r1", settings=settings))
    assert result.artifact is not None
    assert result.artifact.mime == "text/html"
    assert b"Acme - Backend Engineer" in result.artifact.data
    assert result.model_name == "test"
    assert "duration_ms" in result.usage
