import httpx
import pytest
from fastapi import APIRouter, Depends, FastAPI

from app.api.deps import AdminUser, CurrentUser, get_current_user
from tests.integration.helpers import register, set_role

pytestmark = pytest.mark.integration


@pytest.fixture
def guarded(app: FastAPI) -> FastAPI:
    router = APIRouter(prefix="/api/v1/_t")

    @router.get("/private", dependencies=[Depends(get_current_user)])
    async def private() -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {"ok": "yes"}

    @router.get("/admin")
    async def admin(user: AdminUser) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {"admin": user.email}

    @router.get("/whoami")
    async def whoami(user: CurrentUser) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {"email": user.email}

    app.include_router(router)
    return app


async def test_anonymous_gets_401(guarded: FastAPI, client: httpx.AsyncClient) -> None:
    for path in ("private", "admin"):
        r = await client.get(f"/api/v1/_t/{path}")
        assert r.status_code == 401
        assert r.json()["code"] == "not_authenticated"


async def test_non_admin_gets_403(guarded: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    assert (await client.get("/api/v1/_t/private")).status_code == 200
    r = await client.get("/api/v1/_t/admin")
    assert r.status_code == 403
    assert r.json()["code"] == "forbidden"


async def test_admin_gets_200(guarded: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    await set_role(guarded, "ada@example.com", "admin")
    r = await client.get("/api/v1/_t/admin")
    assert r.status_code == 200


async def test_ownership_helper_reports_foreign_resource_as_404(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    import uuid

    from app.core.errors import NotFoundError
    from tests.integration.conftest import new_client
    from tests.integration.helpers import assert_owned_resource_is_404

    owned: dict[uuid.UUID, uuid.UUID] = {}
    router = APIRouter(prefix="/api/v1/_t")

    @router.get("/things/{thing_id}")
    async def thing(thing_id: uuid.UUID, user: CurrentUser) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        if owned.get(thing_id) != user.id:
            raise NotFoundError()
        return {"id": str(thing_id)}

    app.include_router(router)
    await register(client, "a@example.com")
    async with new_client(app) as other:
        await register(other, "b@example.com")
        me = (await client.get("/api/v1/auth/me")).json()
        thing_id = uuid.uuid4()
        owned[thing_id] = uuid.UUID(me["id"])
        await assert_owned_resource_is_404(client, other, f"/api/v1/_t/things/{thing_id}")
