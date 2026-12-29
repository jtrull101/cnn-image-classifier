"""Unpack a downloaded ZIP only when it fits the limits and the disk.

A small archive can hold far more than it weighs, so the size and the number of files and folders
it declares are checked before anything is written. The declared size is enough: ``zipfile`` never
writes more than that for an entry, and fails the checksum of one that holds more.
"""

import os
import shutil
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from img_classifier_api.safe_download import DownloadRefused, positive_setting

_MAX_BYTES_VAR = "IMG_CLASSIFIER_MAX_EXTRACT_BYTES"
_MAX_ENTRIES_VAR = "IMG_CLASSIFIER_MAX_EXTRACT_ENTRIES"
_DEFAULT_MAX_BYTES = 20 * 1024**3
_DEFAULT_MAX_ENTRIES = 1_000_000
_SEPARATOR = "/"
# Parts that name no new file or folder; ``zipfile`` drops them when it unpacks.
_IGNORED_PARTS = frozenset({"", ".", ".."})

type _Tree = dict[str, _Tree]


@dataclass(frozen=True)
class ExtractionLimits:
    """How much one archive may unpack to."""

    max_bytes: int = _DEFAULT_MAX_BYTES
    max_entries: int = _DEFAULT_MAX_ENTRIES

    @classmethod
    def from_environment(cls, env: Mapping[str, str] | None = None) -> "ExtractionLimits":
        """The limits set in ``env`` (default: the process environment).

        Raises:
            DownloadRefused: when a limit is set to something that is not a positive number.
        """
        values = os.environ if env is None else env
        return cls(
            max_bytes=int(positive_setting(values, _MAX_BYTES_VAR, _DEFAULT_MAX_BYTES, int)),
            max_entries=int(positive_setting(values, _MAX_ENTRIES_VAR, _DEFAULT_MAX_ENTRIES, int)),
        )


def _check_entry_count(entries: Sequence[zipfile.ZipInfo], limit: int) -> None:
    """Refuse more than ``limit`` files and folders, counting folders that only paths imply."""
    root: _Tree = {}
    count = 0
    for entry in entries:
        node = root
        for part in entry.filename.split(_SEPARATOR):
            if part in _IGNORED_PARTS:
                continue
            if part not in node:
                node[part] = {}
                count += 1
                if count > limit:
                    raise DownloadRefused(f"The archive holds more than {limit} files and folders")
            node = node[part]


def _check_size(entries: Sequence[zipfile.ZipInfo], limit: int, parent: Path) -> None:
    """Refuse contents larger than ``limit`` or than the space free under ``parent``."""
    size = sum(entry.file_size for entry in entries)
    if size > limit:
        raise DownloadRefused(f"The archive unpacks to more than {limit} bytes")
    if size > shutil.disk_usage(parent).free:
        raise DownloadRefused("The archive unpacks to more than the free disk space")


def extract_zip(
    archive: Path, destination: Path, limits: ExtractionLimits, *, exclusive: bool = False
) -> None:
    """Unpack ``archive`` into ``destination``, requiring a new directory if exclusive.

    Raises:
        DownloadRefused: when the contents are over a limit; nothing is written then.
        zipfile.BadZipFile: when the archive is damaged or misstates a size.
    """
    with zipfile.ZipFile(archive) as contents:
        entries = contents.infolist()
        _check_entry_count(entries, limits.max_entries)
        _check_size(entries, limits.max_bytes, destination.parent)
        existed = destination.exists()
        destination.mkdir(exist_ok=not exclusive)
        try:
            contents.extractall(destination)
        except BaseException:
            if not existed:
                shutil.rmtree(destination)
            raise
