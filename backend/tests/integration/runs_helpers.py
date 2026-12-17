"""Helpers shared by the run lifecycle integration tests."""

import uuid
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat import AgentRun, Message

INPUT: dict[str, Any] = {
    "postings": [
        {
            "text": (
                "We are looking for an AI engineer with strong Python and PostgreSQL experience "
                "to build reliable LLM-powered products."
            ),
            "label": "Acme - AI Engineer",
        }
    ],
    "context": "Acme builds data platforms.",
}


def payload(
    input: dict[str, Any] | None = None, text: str = "AI Engineer at Acme"
) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "message": {
            "id": str(uuid.uuid4()),
            "role": "user",
            "parts": [{"type": "text", "text": text}],
        },
        "input": INPUT if input is None else input,
    }


async def insert_succeeded_run(
    session: AsyncSession,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    input: dict[str, Any],
    output: dict[str, Any],
    agent_id: str = "job-screening",
) -> AgentRun:
    """Insert a succeeded run directly (no model), e.g. to seed a source run.

    The caller commits.
    """
    run = AgentRun(
        user_id=user_id,
        conversation_id=conversation_id,
        agent_id=agent_id,
        status="succeeded",
        input=input,
        output=output,
    )
    session.add(run)
    await session.flush()
    return run


async def new_conversation(client: httpx.AsyncClient, agent_id: str = "job-screening") -> str:
    r = await client.post("/api/v1/conversations", json={"agent_id": agent_id})
    assert r.status_code == 201
    return r.json()["id"]


async def post_input(
    client: httpx.AsyncClient,
    conversation_id: str,
    input: dict[str, Any] | None = None,
) -> httpx.Response:
    return await client.post(
        f"/api/v1/conversations/{conversation_id}/messages", json=payload(input)
    )


async def balance(client: httpx.AsyncClient) -> int:
    return (await client.get("/api/v1/credits")).json()["balance"]


async def runs_of(app: FastAPI, conversation_id: str) -> list[AgentRun]:
    async with app.state.sessionmaker() as session:
        result = await session.execute(
            select(AgentRun).where(AgentRun.conversation_id == uuid.UUID(conversation_id))
        )
        return list(result.scalars())


async def messages_of(app: FastAPI, conversation_id: str) -> list[Message]:
    async with app.state.sessionmaker() as session:
        result = await session.execute(
            select(Message)
            .where(Message.conversation_id == uuid.UUID(conversation_id))
            .order_by(Message.seq)
        )
        return list(result.scalars())
