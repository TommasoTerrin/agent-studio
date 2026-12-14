"""Load and validate a profile file: YAML, schema, and confinement of image paths."""

from pathlib import Path, PurePosixPath, PureWindowsPath

import yaml
from pydantic import ValidationError

from app.profile.schema import Profile

MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})


class ProfileError(Exception):
    """The profile file is missing or invalid. The message names the problem."""


def _yaml_where(exc: yaml.YAMLError) -> str:
    """Position and problem only: PyYAML's own message quotes the offending profile line."""
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None) or "syntax error"
    if mark is None:
        return problem
    return f"line {mark.line + 1}, column {mark.column + 1}: {problem}"


def resolve_profile_image(base_dir: Path, value: str, field: str) -> Path:
    """Return the confined, existing image file for ``value`` or raise ``ProfileError``.

    The path must be relative, free of ``..``, resolve inside ``base_dir``, exist, be at most
    10 MB and be a PNG, JPEG or WebP file (by suffix; the content is checked when embedding).
    """
    if (
        PurePosixPath(value).is_absolute()
        or PureWindowsPath(value).is_absolute()
        or PureWindowsPath(value).drive
        or value.startswith(("/", "\\"))
    ):
        raise ProfileError(f"{field}: image path must be relative to the profile directory")
    if ".." in PurePosixPath(value.replace("\\", "/")).parts:
        raise ProfileError(f"{field}: image path must not contain '..'")
    base = base_dir.resolve()
    candidate = base / value
    try:
        resolved = candidate.resolve(strict=True)
    except (FileNotFoundError, OSError):
        raise ProfileError(f"{field}: image file not found: {value}") from None
    if not resolved.is_relative_to(base):
        raise ProfileError(f"{field}: image must be inside the profile directory")
    if not resolved.is_file():
        raise ProfileError(f"{field}: image file not found: {value}")
    if resolved.suffix.lower() not in IMAGE_SUFFIXES:
        raise ProfileError(f"{field}: image must be a .png, .jpg, .jpeg or .webp file")
    if resolved.stat().st_size > MAX_IMAGE_BYTES:
        raise ProfileError(f"{field}: image is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB")
    return resolved


def _check_images(profile: Profile, base_dir: Path) -> None:
    if profile.identity.photo is not None:
        resolve_profile_image(base_dir, profile.identity.photo, "identity.photo")
    for index, education in enumerate(profile.education):
        if education.badge is not None:
            resolve_profile_image(base_dir, education.badge, f"education.{index}.badge")


def load_profile(path: str | Path) -> Profile:
    """Load and validate a profile. Raises `ProfileError` naming the problem."""
    file = Path(path)
    try:
        raw = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ProfileError(f"candidate profile not found: {file}") from None
    except OSError as exc:
        raise ProfileError(f"candidate profile unreadable: {file} ({exc.strerror})") from None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ProfileError(
            f"candidate profile is not valid YAML: {file} ({_yaml_where(exc)})"
        ) from None
    if not isinstance(data, dict):
        raise ProfileError(f"candidate profile must be a YAML mapping: {file}")
    try:
        profile = Profile.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'profile'}: {e['msg']}" for e in exc.errors()
        )
        raise ProfileError(f"candidate profile invalid ({file}): {problems}") from None
    try:
        _check_images(profile, file.parent)
    except ProfileError as exc:
        raise ProfileError(f"candidate profile invalid ({file}): {exc}") from None
    return profile
