"""Operator commands: `uv run python -m app.cli create-admin|promote --email ...`, and the
profile tools `validate-profile [path]` and `render-cv [--profile PATH] --out PATH`, which need
no database or authentication settings when a profile path is given."""

import argparse
import asyncio
import getpass
import sys
from pathlib import Path

from sqlalchemy import select

from app.core.security import hash_password
from app.core.settings import Settings, get_settings
from app.db.session import create_engine, create_sessionmaker
from app.models.user import User
from app.modules.credits.service import CreditService
from app.profile import ProfileError, load_profile
from app.profile.cv import prepare_cv_assets, render_cv
from app.profile.store import file_version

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


# Under backend/var/ (gitignored) whatever the working directory: the file holds private contacts.
DEFAULT_CV_OUT = str(Path(__file__).resolve().parents[1] / "var" / "cv" / "cv.html")


def _profile_path(explicit: str | None) -> str:
    """The given path, else the configured one (only then are settings needed)."""
    return explicit if explicit is not None else get_settings().candidate_profile_path


def validate_profile(path: str | None) -> int:
    try:
        target = _profile_path(path)
        profile = load_profile(target)
        # Decode the images as the server does at startup, so `ok` means the server will start.
        prepare_cv_assets(profile, Path(target).parent)
    except ProfileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"ok: {target}")
    return 0


def render_cv_file(profile_path: str | None, out: str) -> int:
    try:
        target = Path(_profile_path(profile_path))
        profile = load_profile(target)
        html = render_cv(
            profile,
            prepare_cv_assets(profile, target.parent),
            version=file_version(target.read_bytes()),
        )
    except ProfileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    destination = Path(out)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(html, encoding="utf-8")
    print(f"ok: wrote {destination}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("create-admin", "promote"):
        sub.add_parser(name).add_argument("--email", required=True)
    sub.add_parser("validate-profile").add_argument("path", nargs="?")
    render = sub.add_parser("render-cv")
    render.add_argument("--profile")
    render.add_argument("--out", default=DEFAULT_CV_OUT)
    args = parser.parse_args(argv)
    # Profile tools dispatch before Settings exist: they need no database or JWT configuration.
    if args.command == "validate-profile":
        return validate_profile(args.path)
    if args.command == "render-cv":
        return render_cv_file(args.profile, args.out)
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
