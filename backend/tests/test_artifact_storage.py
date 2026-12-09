import hashlib
import os
from pathlib import Path

import pytest

from app.modules.artifacts.storage import (
    ArtifactStorage,
    InvalidStorageKey,
    LocalArtifactStorage,
    StoredObject,
)

KEY = "11111111-1111-1111-1111-111111111111/22222222-2222-2222-2222-222222222222.html"


def test_put_and_open_roundtrip(tmp_path: Path) -> None:
    storage: ArtifactStorage = LocalArtifactStorage(tmp_path)
    data = b"<html>ciao</html>"
    stored = storage.put(KEY, data)
    assert stored == StoredObject(key=KEY, size=len(data), sha256=hashlib.sha256(data).hexdigest())
    assert storage.open(KEY) == data
    assert (tmp_path / KEY).read_bytes() == data


def test_put_overwrites_atomically_and_leaves_no_temp_files(tmp_path: Path) -> None:
    storage = LocalArtifactStorage(tmp_path)
    storage.put(KEY, b"one")
    storage.put(KEY, b"two")
    assert storage.open(KEY) == b"two"
    leftovers = [p for p in tmp_path.rglob("*") if p.is_file() and p.name != Path(KEY).name]
    assert leftovers == []


def test_failed_write_keeps_previous_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = LocalArtifactStorage(tmp_path)
    storage.put(KEY, b"good")

    def boom(*_: object, **__: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        storage.put(KEY, b"bad")
    monkeypatch.undo()
    assert storage.open(KEY) == b"good"
    assert [p.name for p in (tmp_path / Path(KEY).parent).iterdir()] == [Path(KEY).name]


def test_delete_removes_the_file_and_is_idempotent(tmp_path: Path) -> None:
    storage = LocalArtifactStorage(tmp_path)
    storage.put(KEY, b"x")
    storage.delete(KEY)
    storage.delete(KEY)
    with pytest.raises(FileNotFoundError):
        storage.open(KEY)


@pytest.mark.parametrize(
    "key",
    [
        "../escape.html",
        "a/../../escape.html",
        r"..\escape.html",
        "/etc/passwd",
        "C:/Windows/win.ini",
        r"C:\Windows\win.ini",
        "a/./b.html",
        "a//b.html",
        "",
        ".",
        "..",
        "a/b\x00.html",
    ],
)
def test_traversal_attempts_are_rejected(tmp_path: Path, key: str) -> None:
    root = tmp_path / "root"
    storage = LocalArtifactStorage(root)
    for call in (
        lambda: storage.put(key, b"x"),
        lambda: storage.open(key),
        lambda: storage.delete(key),
    ):
        with pytest.raises(InvalidStorageKey):
            call()
    assert not (tmp_path / "escape.html").exists()


def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    outside.mkdir()
    root.mkdir()
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted on this platform")
    with pytest.raises(InvalidStorageKey):
        LocalArtifactStorage(root).put("link/x.html", b"x")
    assert list(outside.iterdir()) == []
