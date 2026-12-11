"""Profile images (photo, badges) as small, self-contained WebP data URIs."""

import base64
import io
from pathlib import Path

from PIL import Image, ImageOps

from app.profile.loader import ProfileError

_ALLOWED_FORMATS = frozenset({"PNG", "JPEG", "MPO", "WEBP"})
_WEBP_QUALITY = 85


def image_data_uri(path: Path, max_short_side: int) -> str:
    """Return ``path`` as a ``data:image/webp`` URI whose shorter side is at most
    ``max_short_side`` pixels (never upscaled). Alpha is kept, EXIF orientation applied.

    Raises ``ProfileError`` when the file is not a readable PNG, JPEG or WebP image.
    """
    try:
        with Image.open(path) as opened:
            if opened.format not in _ALLOWED_FORMATS:
                raise ProfileError(f"{path.name}: image must be PNG, JPEG or WebP")
            image = ImageOps.exif_transpose(opened)
            has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
            image = image.convert("RGBA" if has_alpha else "RGB")
        width, height = image.size
        short_side = min(width, height)
        if short_side > max_short_side:
            scale = max_short_side / short_side
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            image = image.resize(size, Image.Resampling.LANCZOS)  # pyright: ignore[reportUnknownMemberType]
        buffer = io.BytesIO()
        image.save(buffer, format="WEBP", quality=_WEBP_QUALITY, method=6)
    except ProfileError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ProfileError(f"{path.name}: image could not be read") from None
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/webp;base64,{encoded}"
