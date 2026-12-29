"""Model file discovery shared by startup, HTTP and gRPC."""

import os
from collections.abc import Iterable
from pathlib import Path

DISCOVERY_SEGMENT = "discover"


def is_addressable_model_name(name: str) -> bool:
    """Require a nonblank name that survives HTTP routing as one literal path segment."""
    return bool(name.strip()) and "/" not in name and name not in {".", "..", DISCOVERY_SEGMENT}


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
