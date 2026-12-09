import httpx
import pytest
from fastapi import FastAPI
from pydantic_ai.exceptions import ModelHTTPError
from sqlalchemy import select

from app.models.chat import Artifact
from tests.integration.conftest import new_client
from tests.integration.helpers import assert_owned_resource_is_404, register
from tests.integration.model_helpers import failing_model, use_model
from tests.integration.runs_helpers import new_conversation, post_brief, runs_of

pytestmark = pytest.mark.integration

SECRET = "SECRET-PROVIDER-DETAIL"


async def finished_run(app: FastAPI, client: httpx.AsyncClient) -> tuple[str, str]:
    conv = await new_conversation(client)
    assert (await post_brief(client, conv)).status_code == 200
    await app.state.run_executor.wait_idle()
    (run,) = await runs_of(app, conv)
    return conv, str(run.id)


async def test_owner_reads_a_succeeded_run(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    conv, run_id = await finished_run(app, client)
    r = await client.get(f"/api/v1/runs/{run_id}")
    assert r.status_code == 200
    data = r.json()
    assert data["id"] == run_id
    assert data["status"] == "succeeded"
    assert data["agent_id"] == "prospect-generator"
    assert data["conversation_id"] == conv
    assert data["model"] == "test"
    assert data["error_code"] is None
    assert {"input_tokens", "output_tokens", "duration_ms"} <= data["usage"].keys()
    assert data["created_at"]
    assert data["ended_at"]
    async with app.state.sessionmaker() as session:
        artifact = (await session.execute(select(Artifact))).scalar_one()
    assert data["artifact_id"] == str(artifact.id)
    # The brief and the model output are never part of the run details.
    assert "Acme" not in r.text
    assert "input" not in data
    assert "output" not in data


async def test_failed_run_shows_the_code_without_internal_details(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, failing_model(lambda: ModelHTTPError(500, "claude", SECRET)))
    await register(client)
    _, run_id = await finished_run(app, client)
    r = await client.get(f"/api/v1/runs/{run_id}")
    data = r.json()
    assert data["status"] == "failed"
    assert data["error_code"] == "agent_provider_error"
    assert data["artifact_id"] is None
    assert SECRET not in r.text
    assert "Traceback" not in r.text
    assert "error_message" not in data


async def test_other_users_run_is_404(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "a@example.com")
    _, run_id = await finished_run(app, client)
    async with new_client(app) as other:
        await register(other, "b@example.com")
        await assert_owned_resource_is_404(client, other, f"/api/v1/runs/{run_id}")


async def test_requires_authentication(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    _, run_id = await finished_run(app, client)
    async with new_client(app) as anon:
        assert (await anon.get(f"/api/v1/runs/{run_id}")).status_code == 401
