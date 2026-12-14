"""Keeps `.env.example` and `Settings` in sync. Never reads the real `.env`."""

import re
from pathlib import Path

import pytest

from app.core.settings import Settings
from app.profile import load_profile

pytestmark = pytest.mark.unit

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"
BACKEND = Path(__file__).resolve().parents[1]
PROFILE_PATH_LINE = re.compile(r"^CANDIDATE_PROFILE_PATH=(.+)$", re.MULTILINE)

# Variables used by Compose or the frontend only; the backend does not read them.
NON_BACKEND_KEYS = {"BACKEND_INTERNAL_URL", "NEXT_PUBLIC_REPO_URL"}


def documented_keys(text: str) -> set[str]:
    return set(re.findall(r"^([A-Z][A-Z0-9_]*)=", text, flags=re.MULTILINE))


def setting_keys() -> set[str]:
    return {name.upper() for name in Settings.model_fields}


def undocumented(documented: set[str], settings: set[str]) -> set[str]:
    return settings - documented


def unused(documented: set[str], settings: set[str]) -> set[str]:
    return documented - settings - NON_BACKEND_KEYS


def test_every_setting_is_documented() -> None:
    missing = undocumented(documented_keys(ENV_EXAMPLE.read_text("utf-8")), setting_keys())
    assert not missing, f"Add to .env.example: {sorted(missing)}"


def test_env_example_lists_no_unused_variables() -> None:
    extra = unused(documented_keys(ENV_EXAMPLE.read_text("utf-8")), setting_keys())
    assert not extra, f"Not read by Settings nor in the non-backend allow-list: {sorted(extra)}"


def test_drift_is_detected_for_undocumented_setting() -> None:
    docs = documented_keys(ENV_EXAMPLE.read_text("utf-8"))
    assert undocumented(docs, setting_keys() | {"NEW_UNDOCUMENTED_SETTING"}) == {
        "NEW_UNDOCUMENTED_SETTING"
    }


def test_drift_is_detected_for_unused_variable() -> None:
    docs = documented_keys(ENV_EXAMPLE.read_text("utf-8")) | {"STALE_VARIABLE"}
    assert unused(docs, setting_keys()) == {"STALE_VARIABLE"}


def test_example_profile_path_is_public() -> None:
    match = PROFILE_PATH_LINE.search(ENV_EXAMPLE.read_text("utf-8"))
    assert match is not None, "CANDIDATE_PROFILE_PATH is missing from .env.example"
    profile = load_profile(BACKEND / match.group(1).strip())
    assert profile.metadata.public is True
