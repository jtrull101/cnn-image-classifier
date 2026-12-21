"""Model file discovery shared by startup, HTTP and gRPC."""

from collections.abc import Iterable
from pathlib import Path


def discover_files(directories: Iterable[Path]) -> list[Path]:
    """Search each configured directory once, retaining model and format priority."""
    found: list[Path] = []
    for directory in dict.fromkeys(directories):
        if directory.exists():
            found.extend(directory.glob("*.keras"))
            found.extend(directory.glob("*.h5"))
    return found
