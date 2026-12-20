"""Where datasets live, and the guard that keeps client-supplied paths and names inside it."""

import os
from pathlib import Path


def datasets_dir() -> Path:
    """Return the directory where datasets are stored.

    Respects ``IMG_CLASSIFIER_WORKING_DIR`` env var; defaults to a user-local
    directory.
    """
    env_dir = os.environ.get("IMG_CLASSIFIER_WORKING_DIR", "").strip()
    if env_dir:
        return Path(env_dir) / "datasets"
    return Path.home() / ".local" / "share" / "img_classifier" / "datasets"


def confine(root: Path, value: str) -> Path | None:
    """Resolve ``value`` (absolute, or relative to ``root``) if it lies strictly inside ``root``.

    Symlinks and ``..`` are resolved first, so neither can be used to step outside. Returns
    None for anything outside, for ``root`` itself, and for a value that is not a valid path.
    """
    try:
        resolved_root = root.resolve()
        candidate = (resolved_root / value).resolve()
    except (OSError, ValueError):
        return None
    if candidate == resolved_root or not candidate.is_relative_to(resolved_root):
        return None
    return candidate


def deletion_target(root: Path, name: str) -> Path | None:
    """Only a direct directory name may select a dataset for removal, never an alias."""
    candidate = confine(root, name)
    if candidate is None or candidate.parent != root.resolve() or candidate.name != name:
        return None
    return candidate


def validate_project_name(name: str) -> str:
    """Require a filename prefix that cannot redirect a saved model to another directory."""
    # Space is the first code point after the ASCII control characters.
    if not name or any(char < " " or char in "/\\:" for char in name):
        raise ValueError("Invalid project name")
    return name
