import asyncio
import uuid

import httpx
import pytest
from fastapi import FastAPI

from app.models.chat import Conversation, Message
from app.modules.conversations.service import TITLE_MAX_LENGTH, ConversationService
from tests.integration.conftest import new_client
from tests.integration.helpers import assert_owned_resource_is_404, register

pytestmark = pytest.mark.integration

AGENT = "job-screening"


async def create(client: httpx.AsyncClient) -> dict[str, str]:
    r = await client.post("/api/v1/conversations", json={"agent_id": AGENT})
    assert r.status_code == 201, r.text
    return r.json()


async def test_create_conversation(client: httpx.AsyncClient) -> None:
    await register(client)
    data = await create(client)
    assert data["agent_id"] == AGENT
    assert data["title"]
    assert {"id", "created_at", "updated_at"} <= data.keys()


async def test_create_unknown_agent_is_404(client: httpx.AsyncClient) -> None:
    await register(client)
    r = await client.post("/api/v1/conversations", json={"agent_id": "nope"})
    assert r.status_code == 404
    assert r.json()["code"] == "agent_not_found"


async def test_requires_authentication(app: FastAPI) -> None:
    async with new_client(app) as anon:
        assert (await anon.get("/api/v1/conversations")).status_code == 401
        r = await anon.post("/api/v1/conversations", json={"agent_id": AGENT})
        assert r.status_code == 401


async def test_list_returns_only_own_conversations(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "a@example.com")
    mine = await create(client)
    async with new_client(app) as other:
        await register(other, "b@example.com")
        await create(other)
        theirs = (await other.get("/api/v1/conversations")).json()
        assert theirs["total"] == 1
    data = (await client.get("/api/v1/conversations")).json()
    assert [c["id"] for c in data["items"]] == [mine["id"]]
    assert data["total"] == 1


async def test_list_is_ordered_by_recent_update_and_paginated(client: httpx.AsyncClient) -> None:
    await register(client)
    ids = [(await create(client))["id"] for _ in range(3)]
    data = (await client.get("/api/v1/conversations")).json()
    assert [c["id"] for c in data["items"]] == ids[::-1]
    first = (await client.get("/api/v1/conversations", params={"page_size": 2})).json()
    second = (await client.get("/api/v1/conversations", params={"page_size": 2, "page": 2})).json()
    assert [len(first["items"]), len(second["items"])] == [2, 1]
    assert first["total"] == 3
    assert first["page_size"] == 2


@pytest.mark.parametrize("params", [{"page_size": 101}, {"page_size": 0}, {"page": 0}])
async def test_list_pagination_bounds(client: httpx.AsyncClient, params: dict[str, int]) -> None:
    await register(client)
    assert (await client.get("/api/v1/conversations", params=params)).status_code == 422


async def test_get_conversation_is_owner_only(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "a@example.com")
    conv = await create(client)
    async with new_client(app) as other:
        await register(other, "b@example.com")
        await assert_owned_resource_is_404(client, other, f"/api/v1/conversations/{conv['id']}")


async def add_message(app: FastAPI, conv_id: str, seq: int, role: str) -> None:
    async with app.state.sessionmaker() as session:
        session.add(
            Message(
                conversation_id=uuid.UUID(conv_id),
                seq=seq,
                role=role,
                parts=[{"type": "text", "text": f"{role}-{seq}"}],
            )
        )
        await session.commit()


async def test_get_returns_messages_in_sequence_order(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await create(client)
    for seq, role in [(3, "user"), (1, "user"), (4, "assistant"), (2, "assistant")]:
        await add_message(app, conv["id"], seq, role)
    data = (await client.get(f"/api/v1/conversations/{conv['id']}")).json()
    assert [m["seq"] for m in data["messages"]] == [1, 2, 3, 4]
    assert [m["role"] for m in data["messages"]] == ["user", "assistant", "user", "assistant"]
    assert data["messages"][0]["parts"] == [{"type": "text", "text": "user-1"}]
    assert {"id", "run_id", "created_at"} <= data["messages"][0].keys()


async def test_message_seq_is_unique_per_conversation(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await create(client)
    await add_message(app, conv["id"], 1, "user")
    with pytest.raises(Exception, match="uq_messages_conversation_id"):
        await add_message(app, conv["id"], 1, "assistant")


async def test_title_is_truncated_to_the_column_length(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await create(client)
    async with app.state.sessionmaker() as session:
        row = await session.get(Conversation, uuid.UUID(conv["id"]))
        assert row is not None
        await ConversationService(session).apply_first_title(row, "x" * 200)
        assert len(row.title) == TITLE_MAX_LENGTH


async def test_title_set_from_first_input_only(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    conv = await create(client)
    async with app.state.sessionmaker() as session:
        row = await session.get(Conversation, uuid.UUID(conv["id"]))
        assert row is not None
        service = ConversationService(session)
        await service.apply_first_title(row, "AI Engineer · Acme")
        assert row.title == "AI Engineer · Acme"
        await session.commit()
    await add_message(app, conv["id"], 1, "user")
    async with app.state.sessionmaker() as session:
        row = await session.get(Conversation, uuid.UUID(conv["id"]))
        assert row is not None
        await ConversationService(session).apply_first_title(row, "Other · Corp")
        assert row.title == "AI Engineer · Acme"


async def test_adding_a_message_updates_the_conversation_time(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    first = await create(client)
    await asyncio.sleep(0.01)
    second = await create(client)
    async with app.state.sessionmaker() as session:
        row = await session.get(Conversation, uuid.UUID(first["id"]))
        assert row is not None
        await ConversationService(session).append_message(
            row, "user", [{"type": "text", "text": "hi"}]
        )
        await session.commit()
    data = (await client.get("/api/v1/conversations")).json()
    assert [c["id"] for c in data["items"]] == [first["id"], second["id"]]


async def create_for(client: httpx.AsyncClient, agent_id: str) -> str:
    r = await client.post("/api/v1/conversations", json={"agent_id": agent_id})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def test_exclude_agent_id_leaves_out_the_named_agents(
    client: httpx.AsyncClient,
) -> None:
    await register(client)
    screening = await create_for(client, "job-screening")
    workout = await create_for(client, "workout")

    everything = (await client.get("/api/v1/conversations")).json()
    filtered = (
        await client.get("/api/v1/conversations", params={"exclude_agent_id": "workout"})
    ).json()

    assert {c["id"] for c in everything["items"]} == {screening, workout}
    assert [c["id"] for c in filtered["items"]] == [screening]
    assert filtered["total"] == 1
    assert filtered["page"] == 1 and filtered["page_size"] == 20


async def test_exclude_agent_id_is_repeatable_and_keeps_the_order(
    client: httpx.AsyncClient,
) -> None:
    await register(client)
    first = await create_for(client, "job-screening")
    await create_for(client, "workout")
    second = await create_for(client, "job-screening")

    one = (
        await client.get("/api/v1/conversations", params=[("exclude_agent_id", "workout")])
    ).json()
    both = (
        await client.get(
            "/api/v1/conversations",
            params=[
                ("exclude_agent_id", "workout"),
                ("exclude_agent_id", "job-screening"),
            ],
        )
    ).json()

    assert [c["id"] for c in one["items"]] == [second, first]
    assert both["items"] == []
    assert both["total"] == 0


async def test_exclude_unknown_agent_changes_nothing(client: httpx.AsyncClient) -> None:
    await register(client)
    screening = await create_for(client, "job-screening")
    workout = await create_for(client, "workout")

    plain = (await client.get("/api/v1/conversations")).json()
    unknown = (
        await client.get("/api/v1/conversations", params={"exclude_agent_id": "does-not-exist"})
    ).json()

    assert unknown == plain
    assert {c["id"] for c in unknown["items"]} == {screening, workout}
