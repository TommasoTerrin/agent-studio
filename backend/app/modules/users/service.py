"""Accounts and sessions. Owns the transaction of registration and login."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import hash_password, password_needs_rehash, verify_password
from app.models.user import User
from app.modules.credits.service import CreditService


def email_taken() -> AppError:
    return AppError("email_taken", 409, "Email already registered")


def invalid_credentials() -> AppError:
    return AppError("invalid_credentials", 401, "Invalid email or password")


class AuthService:
    def __init__(self, session: AsyncSession, initial_grant: int = 10) -> None:
        self.session = session
        self.initial_grant = initial_grant

    async def register(self, email: str, password: str) -> User:
        email = email.strip().lower()
        existing = await self.session.execute(select(User.id).where(User.email == email))
        if existing.scalar_one_or_none() is not None:
            raise email_taken()
        user = User(email=email, password_hash=hash_password(password), role="user")
        self.session.add(user)
        try:
            await self.session.flush()
            await CreditService(self.session).open_wallet(user.id, self.initial_grant)
            await self.session.commit()
        except IntegrityError:  # concurrent registration of the same email
            await self.session.rollback()
            raise email_taken() from None
        return user

    async def authenticate(self, email: str, password: str) -> User:
        result = await self.session.execute(select(User).where(User.email == email.strip()))
        user = result.scalar_one_or_none()
        valid = verify_password(password, user.password_hash if user else None)
        if user is None or not valid or not user.is_active:
            raise invalid_credentials()
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
            await self.session.commit()
        return user
