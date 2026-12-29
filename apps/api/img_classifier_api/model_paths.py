"""Model file discovery shared by startup, HTTP and gRPC."""

import os
from collections.abc import Iterable
from pathlib import Path

DISCOVERY_SEGMENT = "discover"


def is_addressable_model_name(name: str) -> bool:
    """Require a nonblank name that survives HTTP routing as one literal path segment."""
    return bool(name.strip()) and "/" not in name and name not in {".", "..", DISCOVERY_SEGMENT}


def model_load_name(path: Path, alias: str | None, directories: Iterable[Path]) -> str:
    """Check an explicit alias first, but derive a name only for a confined resolved path."""
    if alias is not None and not is_addressable_model_name(alias):
        raise ValueError
    if not any(path.is_relative_to(directory) for directory in directories):
        raise PermissionError
    if alias is not None:
        return alias
    if not is_addressable_model_name(path.stem):
        raise ValueError
    return path.stem


def discover_files(directories: Iterable[Path]) -> list[Path]:
    """Search each configured directory once, retaining model and format priority."""
    found: list[Path] = []
    for directory in dict.fromkeys(directories):
        keras: list[Path] = []
        legacy: list[Path] = []
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    name = os.path.normcase(entry.name)
                    if name.endswith(".keras"):
                        keras.append(directory / entry.name)
                    elif name.endswith(".h5"):
                        legacy.append(directory / entry.name)
        except OSError:
            # Match Path.glob when a directory disappears or becomes unreadable.
            continue
        found.extend(keras)
        found.extend(legacy)
    return found
