from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.agents.registry import HIDDEN_AGENTS, AgentRegistry
from app.api.deps import CurrentUser

router = APIRouter(prefix="/agents", tags=["agents"])


class AgentInfo(BaseModel):
    id: str
    name: str
    description: str
    credit_cost: int
    cost_unit_size: int
    action_costs: dict[str, int]
    input_schema: dict[str, Any]


@router.get("")
async def list_agents(request: Request, _user: CurrentUser) -> list[AgentInfo]:
    registry: AgentRegistry = request.app.state.agent_registry
    return [
        AgentInfo(
            id=a.id,
            name=a.name,
            description=a.description,
            credit_cost=a.credit_cost,
            cost_unit_size=a.cost_unit_size,
            action_costs=dict(a.action_costs),
            input_schema=a.input_model.model_json_schema(),
        )
        for a in registry.all()
        if a.id not in HIDDEN_AGENTS
    ]
