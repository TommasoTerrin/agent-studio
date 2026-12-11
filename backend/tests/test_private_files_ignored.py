import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

PRIVATE_PATHS = [
    "backend/profiles/private/photo.png",
    "backend/profiles/private/x.private.yaml",
    "backend/profiles/me.private.yaml",
    "backend/profiles/me.private.png",
]


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
@pytest.mark.parametrize("path", PRIVATE_PATHS)
def test_private_profile_files_are_ignored_by_git(path: str) -> None:
    # Fixed argv, no shell, paths are test constants: nothing here is attacker-controlled.
    result = subprocess.run(  # noqa: S603
        ["git", "check-ignore", "-q", path],  # noqa: S607
        cwd=REPO,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, f"{path} is not ignored by git"


def test_dockerignore_excludes_private_profile_files() -> None:
    lines = (REPO / "backend" / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "profiles/private" in lines
    assert "profiles/*.private.*" in lines
