"""Operator commands: `uv run python -m app.cli create-admin|promote --email ...`."""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.core.settings import Settings, get_settings
from app.db.session import create_engine, create_sessionmaker
from app.models.user import User
from app.modules.credits.service import CreditService

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128


class CliError(Exception):
    pass


async def promote(settings: Settings, email: str) -> None:
    engine = create_engine(settings)
    try:
        async with create_sessionmaker(engine)() as session:
            user = (
                await session.execute(select(User).where(User.email == email.strip()))
            ).scalar_one_or_none()
            if user is None:
                raise CliError("No user with that email.")
            user.role = "admin"
            await session.commit()
    finally:
        await engine.dispose()


async def create_admin(settings: Settings, email: str, password: str) -> None:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise CliError(
            f"Password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters long."
        )
    engine = create_engine(settings)
    try:
        async with create_sessionmaker(engine)() as session:
            existing = (
                await session.execute(select(User.id).where(User.email == email.strip()))
            ).scalar_one_or_none()
            if existing is not None:
                raise CliError("A user with that email already exists; use `promote`.")
            user = User(
                email=email.strip().lower(), password_hash=hash_password(password), role="admin"
            )
            session.add(user)
            await session.flush()
            await CreditService(session).open_wallet(user.id, settings.credits_initial_grant)
            await session.commit()
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("create-admin", "promote"):
        sub.add_parser(name).add_argument("--email", required=True)
    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        if args.command == "promote":
            asyncio.run(promote(settings, args.email))
        else:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Repeat password: "):
                raise CliError("Passwords do not match.")
            asyncio.run(create_admin(settings, args.email, password))
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"ok: {args.email} is now an admin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
