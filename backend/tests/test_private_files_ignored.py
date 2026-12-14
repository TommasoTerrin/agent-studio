import shutil
import subprocess
from pathlib import Path

import pytest

from app.profile import load_profile

REPO = Path(__file__).resolve().parents[2]

PROFILES = "backend/profiles"
ALLOWED_TRACKED = {f"{PROFILES}/TEMPLATE.yaml", f"{PROFILES}/example.synthetic.yaml"}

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


def _tracked_profile_files() -> list[str]:
    result = subprocess.run(  # noqa: S603
        ["git", "ls-files", PROFILES],  # noqa: S607
        cwd=REPO,
        capture_output=True,
        check=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line]


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_public_profile_files_are_not_ignored() -> None:
    public = [path for path in _tracked_profile_files() if ".public." in Path(path).name]
    assert public, "no committed *.public.* profile file"
    for path in public:
        # Fixed argv, no shell, paths come from git itself: nothing is attacker-controlled.
        result = subprocess.run(  # noqa: S603
            ["git", "check-ignore", "-q", path],  # noqa: S607
            cwd=REPO,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 1, f"{path} is ignored by git"


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_tracked_profile_files_are_template_synthetic_or_public() -> None:
    unexpected = [
        path
        for path in _tracked_profile_files()
        if path not in ALLOWED_TRACKED and ".public." not in Path(path).name
    ]
    assert not unexpected, (
        f"Only template, synthetic or *.public.* files may be committed: {unexpected}"
    )


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_tracked_public_profiles_load_as_public() -> None:
    public = [path for path in _tracked_profile_files() if path.endswith(".public.yaml")]
    assert public, "no committed *.public.yaml profile"
    for path in public:
        profile = load_profile(REPO / path)
        assert profile.metadata.public is True, f"{path} must be marked public"
