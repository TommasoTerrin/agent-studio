import base64
import io
from pathlib import Path

import pytest
from PIL import Image

from app.profile.images import image_data_uri
from app.profile.loader import ProfileError

PREFIX = "data:image/webp;base64,"


def _decode(uri: str) -> Image.Image:
    assert uri.startswith(PREFIX)
    image = Image.open(io.BytesIO(base64.b64decode(uri[len(PREFIX) :])))
    image.load()
    return image


def _save(tmp_path: Path, image: Image.Image, name: str) -> Path:
    path = tmp_path / name
    image.save(path)
    return path


def test_transparent_png_keeps_alpha(tmp_path: Path) -> None:
    source = Image.new("RGBA", (100, 100), (200, 50, 50, 255))
    source.putpixel((0, 0), (0, 0, 0, 0))
    path = _save(tmp_path, source, "cutout.png")
    result = _decode(image_data_uri(path, 800))
    assert result.mode == "RGBA"
    alpha = result.getchannel("A")
    assert alpha.getpixel((0, 0)) == 0
    assert alpha.getpixel((50, 50)) == 255


def test_opaque_image_is_rgb(tmp_path: Path) -> None:
    path = _save(tmp_path, Image.new("RGB", (50, 50), (10, 20, 30)), "plain.jpg")
    assert _decode(image_data_uri(path, 800)).mode == "RGB"


def test_large_image_is_downscaled(tmp_path: Path) -> None:
    path = _save(tmp_path, Image.new("RGB", (2000, 3000), (1, 2, 3)), "big.png")
    assert _decode(image_data_uri(path, 800)).size == (800, 1200)


def test_small_image_not_upscaled(tmp_path: Path) -> None:
    path = _save(tmp_path, Image.new("RGB", (100, 150), (1, 2, 3)), "small.png")
    assert _decode(image_data_uri(path, 800)).size == (100, 150)


def test_output_is_webp_data_uri(tmp_path: Path) -> None:
    path = _save(tmp_path, Image.new("RGB", (20, 20)), "a.png")
    assert image_data_uri(path, 240).startswith(PREFIX)


def test_output_is_deterministic(tmp_path: Path) -> None:
    path = _save(tmp_path, Image.new("RGB", (64, 64), (9, 9, 9)), "a.png")
    assert image_data_uri(path, 240) == image_data_uri(path, 240)


def test_non_image_file_raises_profile_error(tmp_path: Path) -> None:
    path = tmp_path / "fake.png"
    path.write_text("not an image", encoding="utf-8")
    with pytest.raises(ProfileError, match=r"fake\.png"):
        image_data_uri(path, 800)


def test_unsupported_format_raises_profile_error(tmp_path: Path) -> None:
    path = _save(tmp_path, Image.new("RGB", (10, 10)), "x.gif")
    renamed = path.rename(tmp_path / "x.png")
    with pytest.raises(ProfileError, match="PNG, JPEG or WebP"):
        image_data_uri(renamed, 800)
