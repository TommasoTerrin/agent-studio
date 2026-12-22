import json
from pathlib import Path
from typing import Any, NoReturn, cast

import pytest

from app import cli
from app.profile import load_profile
from app.profile.cv import prepare_cv_assets, render_cv
from app.profile.store import file_version
from app.profile.yaml_io import load_yaml_text, to_plain

SYNTHETIC = Path(__file__).resolve().parents[2] / "profiles" / "example.synthetic.yaml"


@pytest.fixture(autouse=True)
def no_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Profile commands must work without database or JWT settings."""

    def boom() -> NoReturn:
        raise AssertionError("get_settings() must not be called when a path is given")

    monkeypatch.setattr(cli, "get_settings", boom)


def test_validate_synthetic_ok(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate-profile", str(SYNTHETIC)]) == 0
    assert capsys.readouterr().out == f"ok: {SYNTHETIC}\n"


def test_validate_invalid_headline_fails_naming_headline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data: dict[str, Any] = cast(
        "dict[str, Any]", to_plain(load_yaml_text(SYNTHETIC.read_text(encoding="utf-8")))
    )
    data["identity"]["headline"] = "Chief Wizard"
    bad = tmp_path / "bad.yaml"
    bad.write_text(json.dumps(data), encoding="utf-8")
    assert cli.main(["validate-profile", str(bad)]) == 1
    err = capsys.readouterr().err
    assert "headline" in err
    assert "Chief Wizard" not in err


def test_validate_decodes_images(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # A photo whose content is not PNG/JPEG/WebP must fail here, not at server startup.
    data: Any = to_plain(load_yaml_text(SYNTHETIC.read_text(encoding="utf-8")))
    data["identity"]["photo"] = "photo.png"
    (tmp_path / "photo.png").write_bytes(b"GIF89a" + b"\x00" * 64)
    profile = tmp_path / "p.yaml"
    profile.write_text(json.dumps(data), encoding="utf-8")
    assert cli.main(["validate-profile", str(profile)]) == 1
    assert "photo.png" in capsys.readouterr().err


def test_render_cv_default_out_is_under_backend() -> None:
    # Independent of the working directory, and inside the gitignored backend/var/.
    backend = Path(cli.__file__).resolve().parents[1]
    assert Path(cli.DEFAULT_CV_OUT) == backend / "var" / "cv" / "cv.html"


def test_validate_missing_file_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate-profile", str(tmp_path / "nope.yaml")]) == 1
    assert "not found" in capsys.readouterr().err


def test_validate_does_not_need_db_settings(capsys: pytest.CaptureFixture[str]) -> None:
    # `no_settings` makes get_settings() raise; an explicit path must still work.
    assert cli.main(["validate-profile", str(SYNTHETIC)]) == 0
    capsys.readouterr()


def test_render_cv_writes_same_html_as_render_cv_function(tmp_path: Path) -> None:
    out = tmp_path / "cv.html"
    assert cli.main(["render-cv", "--profile", str(SYNTHETIC), "--out", str(out)]) == 0
    profile = load_profile(SYNTHETIC)
    version = file_version(SYNTHETIC.read_bytes())
    expected = render_cv(profile, prepare_cv_assets(profile, SYNTHETIC.parent), version=version)
    assert out.read_text(encoding="utf-8") == expected


def test_render_cv_creates_parent_dir(tmp_path: Path) -> None:
    out = tmp_path / "deep" / "er" / "cv.html"
    assert cli.main(["render-cv", "--profile", str(SYNTHETIC), "--out", str(out)]) == 0
    assert out.is_file()


def test_render_cv_invalid_profile_fails_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "cv.html"
    assert cli.main(["render-cv", "--profile", str(tmp_path / "nope.yaml"), "--out", str(out)]) == 1
    assert not out.exists()
    assert "error:" in capsys.readouterr().err
