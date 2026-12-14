"""Images the CV embeds, prepared once at startup (the profile is immutable at runtime)."""

from dataclasses import dataclass, field
from pathlib import Path

from app.profile.images import image_data_uri
from app.profile.loader import resolve_profile_image
from app.profile.schema import Profile

PHOTO_MAX_SHORT_SIDE = 800  # about a 68 mm frame at 300 dpi
BADGE_MAX_SHORT_SIDE = 240


@dataclass(frozen=True, slots=True)
class CvAssets:
    photo: str | None = None
    badges: dict[int, str] = field(default_factory=dict[int, str])  # by education index


def prepare_cv_assets(profile: Profile, profile_dir: Path) -> CvAssets:
    """Embed the photo and badges as data URIs. Raises ``ProfileError`` on unreadable images."""
    photo: str | None = None
    if profile.identity.photo is not None:
        path = resolve_profile_image(profile_dir, profile.identity.photo, "identity.photo")
        photo = image_data_uri(path, PHOTO_MAX_SHORT_SIDE)
    badges: dict[int, str] = {}
    for index, education in enumerate(profile.education):
        if education.badge is not None:
            path = resolve_profile_image(profile_dir, education.badge, f"education.{index}.badge")
            badges[index] = image_data_uri(path, BADGE_MAX_SHORT_SIDE)
    return CvAssets(photo=photo, badges=badges)
