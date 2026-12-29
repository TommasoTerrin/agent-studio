"""The backend container may write only `profiles/private/` (design decision 11)."""

from pathlib import Path
from typing import Any, cast

from app.profile.yaml_io import load_yaml_text, to_plain

REPO = Path(__file__).resolve().parents[2]
COMPOSE = REPO / "docker-compose.yml"

READ_ONLY = "./backend/profiles:/app/profiles:ro"
READ_WRITE = "./backend/profiles/private:/app/profiles/private"


def _backend_volumes() -> list[Any]:
    plain = to_plain(load_yaml_text(COMPOSE.read_text(encoding="utf-8")))
    document = cast("dict[str, Any]", plain)
    services = cast("dict[str, Any]", document["services"])
    backend = cast("dict[str, Any]", services["backend"])
    return cast("list[Any]", backend["volumes"])


def test_backend_mounts_profiles_read_only_and_private_read_write() -> None:
    volumes = _backend_volumes()
    assert READ_ONLY in volumes
    assert READ_WRITE in volumes
    # The only mounts under profiles/ are those two: nothing else is writable from the container.
    under_profiles = [
        entry
        for entry in volumes
        if isinstance(entry, str) and entry.split(":")[0].startswith("./backend/profiles")
    ]
    assert sorted(under_profiles) == sorted([READ_ONLY, READ_WRITE])


def test_no_other_profile_path_is_mounted_writable() -> None:
    for entry in _backend_volumes():
        if not isinstance(entry, str):
            continue
        source, _, rest = entry.partition(":")
        if not source.startswith("./backend/profiles"):
            continue
        options = rest.split(":")[1:]
        if source == "./backend/profiles":
            assert "ro" in options, "the profiles tree must stay read-only"
        else:
            assert "ro" not in options, f"{source} is mounted read-only"
