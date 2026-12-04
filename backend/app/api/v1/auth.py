import uuid

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import SESSION_COOKIE, CurrentUser, SessionDep
from app.core.security import create_access_token
from app.core.settings import Settings
from app.models.user import User
from app.modules.credits.service import CreditService
from app.modules.users.service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=10, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str


class MeOut(UserOut):
    credits: int


def _set_session_cookie(response: Response, request: Request, user: User) -> None:
    settings: Settings = request.app.state.settings
    ttl = settings.jwt_access_token_ttl_minutes
    token = create_access_token(
        user.id, user.token_version, settings.jwt_secret_key.get_secret_value(), ttl_minutes=ttl
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=ttl * 60,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
    )


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest, request: Request, response: Response, session: SessionDep
) -> UserOut:
    settings: Settings = request.app.state.settings
    service = AuthService(session, settings.credits_initial_grant)
    user = await service.register(body.email, body.password)
    _set_session_cookie(response, request, user)
    return UserOut(id=user.id, email=user.email, role=user.role)


@router.post("/login")
async def login(
    body: LoginRequest, request: Request, response: Response, session: SessionDep
) -> UserOut:
    user = await AuthService(session).authenticate(body.email, body.password)
    _set_session_cookie(response, request, user)
    return UserOut(id=user.id, email=user.email, role=user.role)


@router.post("/logout", status_code=204)
async def logout(request: Request) -> Response:
    settings: Settings = request.app.state.settings
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
    )
    return response


@router.get("/me")
async def me(user: CurrentUser, session: SessionDep) -> MeOut:
    credits = await CreditService(session).balance(user.id)
    return MeOut(id=user.id, email=user.email, role=user.role, credits=credits)
