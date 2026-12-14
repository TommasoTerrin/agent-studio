"""Printable CV rendered from the candidate profile."""

from app.profile.cv.assets import CvAssets, prepare_cv_assets
from app.profile.cv.render import render_cv

__all__ = ["CvAssets", "prepare_cv_assets", "render_cv"]
