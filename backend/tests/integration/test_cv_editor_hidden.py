"""The cv-editor agent is hidden: no agent catalogue entry and no conversation list item."""

import httpx
import pytest

from tests.integration.helpers import register

pytestmark = pytest.mark.integration


async def test_conversation_list_hides_cv_editor(client: httpx.AsyncClient) -> None:
    await register(client)
    hidden = await client.post("/api/v1/conversations", json={"agent_id": "cv-editor"})
    assert hidden.status_code == 201
    listed = await client.get("/api/v1/conversations")
    assert listed.status_code == 200
    assert listed.json()["items"] == []
    assert listed.json()["total"] == 0

    visible = await client.post("/api/v1/conversations", json={"agent_id": "job-screening"})
    assert visible.status_code == 201
    listed = await client.get("/api/v1/conversations")
    assert [item["agent_id"] for item in listed.json()["items"]] == ["job-screening"]
    assert listed.json()["total"] == 1
    detail = await client.get(f"/api/v1/conversations/{hidden.json()['id']}")
    assert detail.status_code == 200


async def test_agent_catalogue_hides_cv_editor(client: httpx.AsyncClient) -> None:
    await register(client)
    response = await client.get("/api/v1/agents")
    assert response.status_code == 200
    ids = [agent["id"] for agent in response.json()]
    assert "job-screening" in ids
    assert "cv-editor" not in ids
