"""Why a profile file may be edited, or why not (ADR 0009, decision 3).

The rules are pure path and metadata checks: the profile file must sit under a ``profiles/private``
folder (after resolving symlinks) and must be a plain, single-document YAML stream. Synthetic and
public profiles are never editable, whatever their path.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from ruamel.yaml.composer import ComposerError

from app.profile.loader import Profile
from app.profile.yaml_io import has_unsupported_yaml, load_yaml_text

AccessReason = Literal["synthetic", "public", "unsupported_yaml", "outside_private", "not_writable"]

_EXTRA_DOCUMENT = "another document"


@dataclass(frozen=True)
class Editable:
    """The profile copy can be edited and saved."""


@dataclass(frozen=True)
class ReadOnly:
    """The profile cannot be edited; ``reason`` tells the UI which explanation to show."""

    reason: AccessReason


ProfileAccess = Editable | ReadOnly


def profile_access(profile: Profile, path: str | Path) -> ProfileAccess:
    """Decide whether the file at ``path`` may be edited.

    Raises ``ruamel.yaml.error.MarkedYAMLError`` when the file is not valid YAML: the caller reports
    the position without echoing any profile text.
    """
    if profile.metadata.synthetic:
        return ReadOnly("synthetic")
    if profile.metadata.public:
        return ReadOnly("public")
    resolved = Path(path).resolve()
    if not _in_private_folder(resolved):
        return ReadOnly("outside_private")
    try:
        text = resolved.read_text(encoding="utf-8")
    except OSError:
        return ReadOnly("not_writable")
    if _has_unsupported_structure(text):
        return ReadOnly("unsupported_yaml")
    if not _folder_writable(resolved.parent):
        return ReadOnly("not_writable")
    return Editable()


def _in_private_folder(path: Path) -> bool:
    """True when an ancestor is a ``private`` folder inside a ``profiles`` folder."""
    return any(
        parent.name == "private" and parent.parent.name == "profiles" for parent in path.parents
    )


def _has_unsupported_structure(text: str) -> bool:
    try:
        tree = load_yaml_text(text)
    except ComposerError as exc:
        problem = cast("object", getattr(exc, "problem", None))
        if isinstance(problem, str) and _EXTRA_DOCUMENT in problem:
            return True
        raise
    return has_unsupported_yaml(tree)


def _folder_writable(folder: Path) -> bool:
    # Saving writes a temporary file next to the profile and renames it over the original.
    try:
        return os.access(folder, os.W_OK)
    except OSError:
        return False
