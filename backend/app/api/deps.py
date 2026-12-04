"""Shared FastAPI dependencies: sessions and the current user."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import TokenError, decode_access_token
from app.core.settings import Settings
from app.db.session import get_session
from app.models.user import User

SESSION_COOKIE = "agent_studio_session"

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def not_authenticated() -> AppError:
    return AppError("not_authenticated", 401, "Not authenticated")


async def get_current_user(request: Request, session: SessionDep) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise not_authenticated()
    settings: Settings = request.app.state.settings
    try:
        claims = decode_access_token(token, settings.jwt_secret_key.get_secret_value())
    except TokenError:
        raise not_authenticated() from None
    result = await session.execute(select(User).where(User.id == claims.user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or user.token_version != claims.token_version:
        raise not_authenticated()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise AppError("forbidden", 403, "Forbidden", "Administrator role required.")
    return user


AdminUser = Annotated[User, Depends(require_admin)]
