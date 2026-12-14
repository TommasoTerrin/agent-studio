import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.chat import Conversation, Message
from app.models.credits import CreditTransaction
from tests.integration.conftest import new_client
from tests.integration.helpers import register, set_balance
from tests.integration.runs_helpers import (
    INPUT,
    balance,
    messages_of,
    new_conversation,
    payload,
    post_input,
    runs_of,
)

pytestmark = pytest.mark.integration


async def user_id(client: httpx.AsyncClient) -> uuid.UUID:
    return uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])


async def test_accepted_run_debits_and_starts_streaming(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await new_conversation(client)
    r = await post_input(client, conv)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["x-vercel-ai-ui-message-stream"] == "v1"
    assert await balance(client) == 9
    (run,) = await runs_of(app, conv)
    assert run.status in ("running", "succeeded")
    assert run.input["postings"][0]["label"] == "Acme - AI Engineer"
    (message,) = [m for m in await messages_of(app, conv) if m.role == "user"]
    assert message.run_id == run.id
    assert message.seq == 1
    assert message.parts[0] == {"type": "text", "text": "AI Engineer at Acme"}
    detail = (await client.get(f"/api/v1/conversations/{conv}")).json()
    assert detail["title"] == "Screening · Acme - AI Engineer"


async def test_no_credits_is_402_and_persists_nothing(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    await set_balance(app, await user_id(client), 0)
    conv = await new_conversation(client)
    r = await post_input(client, conv)
    assert r.status_code == 402
    assert r.json()["code"] == "insufficient_credits"
    assert await runs_of(app, conv) == []
    assert await messages_of(app, conv) == []
    assert (await client.get(f"/api/v1/conversations/{conv}")).json()["title"] == "New screening"
    assert await balance(client) == 0


async def test_foreign_conversation_is_404_and_nothing_is_debited(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client, "a@example.com")
    conv = await new_conversation(client)
    async with new_client(app) as other:
        await register(other, "b@example.com")
        r = await post_input(other, conv)
        assert r.status_code == 404
        assert await balance(other) == 10
    assert await runs_of(app, conv) == []


async def test_unknown_conversation_is_404(client: httpx.AsyncClient) -> None:
    await register(client)
    r = await post_input(client, str(uuid.uuid4()))
    assert r.status_code == 404


@pytest.mark.parametrize(
    "bad",
    [
        {**INPUT, "postings": [{"text": "too short"}]},
        {**INPUT, "postings": []},
        {**INPUT, "unexpected": "field"},
        {k: v for k, v in INPUT.items() if k != "postings"},
    ],
)
async def test_invalid_input_is_422_and_persists_nothing(
    app: FastAPI, client: httpx.AsyncClient, bad: dict[str, Any]
) -> None:
    await register(client)
    conv = await new_conversation(client)
    r = await post_input(client, conv, bad)
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"
    assert "too short" not in r.text  # the submitted input is never echoed
    assert await runs_of(app, conv) == []
    assert await messages_of(app, conv) == []
    assert await balance(client) == 10


async def test_message_must_be_a_user_message(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    conv = await new_conversation(client)
    body = payload()
    body["message"]["role"] = "assistant"
    r = await client.post(f"/api/v1/conversations/{conv}/messages", json=body)
    assert r.status_code == 422
    assert await runs_of(app, conv) == []


async def test_requires_authentication(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    conv = await new_conversation(client)
    async with new_client(app) as anon:
        assert (await post_input(anon, conv)).status_code == 401


def many_postings(count: int) -> dict[str, Any]:
    base: dict[str, Any] = INPUT["postings"][0]
    return {
        **INPUT,
        "postings": [{**base, "label": f"Role {index}"} for index in range(1, count + 1)],
    }


async def test_cost_follows_posting_count(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    conv = await new_conversation(client)
    assert (await post_input(client, conv, many_postings(5))).status_code == 200
    await app.state.run_executor.wait_idle()
    (run,) = await runs_of(app, conv)
    async with app.state.sessionmaker() as session:
        entries = (
            await session.execute(
                select(CreditTransaction.type, CreditTransaction.amount).where(
                    CreditTransaction.run_id == run.id
                )
            )
        ).all()
    assert [(entry_type, amount) for entry_type, amount in entries] == [("run_debit", -2)]
    assert await balance(client) == 8


async def test_too_many_postings_is_422_and_nothing_persisted(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await new_conversation(client)
    r = await post_input(client, conv, many_postings(7))
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"
    assert await runs_of(app, conv) == []
    assert await messages_of(app, conv) == []
    assert await balance(client) == 10


async def insert_retired_conversation(app: FastAPI, owner: uuid.UUID) -> str:
    async with app.state.sessionmaker() as session:
        conversation = Conversation(
            user_id=owner, agent_id="prospect-generator", title="Old AI Engineer"
        )
        session.add(conversation)
        await session.commit()
        return str(conversation.id)


async def insert_message(app: FastAPI, conversation_id: str, text: str) -> None:
    async with app.state.sessionmaker() as session:
        session.add(
            Message(
                conversation_id=uuid.UUID(conversation_id),
                seq=1,
                role="user",
                parts=[{"type": "text", "text": text}],
            )
        )
        await session.commit()


async def test_retired_agent_conversation_rejects_input(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await insert_retired_conversation(app, await user_id(client))
    r = await post_input(client, conv)
    assert r.status_code == 404
    assert r.json()["code"] == "agent_not_found"
    assert await runs_of(app, conv) == []
    assert await balance(client) == 10


async def test_retired_agent_conversation_is_readable(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await insert_retired_conversation(app, await user_id(client))
    await insert_message(app, conv, "Old brief")
    r = await client.get(f"/api/v1/conversations/{conv}")
    assert r.status_code == 200
    data = r.json()
    assert data["agent_id"] == "prospect-generator"
    assert [message["parts"][0]["text"] for message in data["messages"]] == ["Old brief"]


async def test_create_conversation_for_retired_agent_is_404(
    client: httpx.AsyncClient,
) -> None:
    await register(client)
    r = await client.post("/api/v1/conversations", json={"agent_id": "prospect-generator"})
    assert r.status_code == 404
    assert r.json()["code"] == "agent_not_found"
