"""An archive may not unpack to more than the limits or the disk allow."""

import shutil
import struct
import time
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from img_classifier_api.safe_download import DownloadRefused
from img_classifier_api.safe_extract import ExtractionLimits, extract_zip

pytestmark = pytest.mark.unit

_ROOMY = ExtractionLimits(max_bytes=1024**2, max_entries=100)
_TOO_BIG = "The archive unpacks to more than 10 bytes"
_TOO_MANY = "The archive holds more than 3 files and folders"
_NO_SPACE = "The archive unpacks to more than the free disk space"


def _zip(path: Path, entries: Sequence[tuple[str, bytes]]) -> Path:
    """Write a compressed ZIP holding ``entries``."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries:
            archive.writestr(name, content)
    return path


@pytest.mark.parametrize(
    ("entries", "limits"),
    [
        pytest.param(
            [("a", b"12345"), ("b", b"67890")], ExtractionLimits(10, 100), id="10-of-10-bytes->ok"
        ),
        pytest.param(
            [("d/a", b"1"), ("d/b", b"2")], ExtractionLimits(100, 3), id="3-of-3-entries->ok"
        ),
        pytest.param(
            [("d/", b""), ("d/a", b"1"), ("d/b", b"2")],
            ExtractionLimits(100, 3),
            id="listed-folder-counted-once->ok",
        ),
        pytest.param(
            [("./d//a", b"1"), ("d/../d/b", b"2")],
            ExtractionLimits(100, 4),
            id="dot-parts-not-counted->ok",
        ),
    ],
)
def test_an_archive_within_the_limits_is_unpacked(
    tmp_path: Path, entries: list[tuple[str, bytes]], limits: ExtractionLimits
) -> None:
    """Reaching a limit exactly is allowed."""
    destination = tmp_path / "out"

    extract_zip(_zip(tmp_path / "a.zip", entries), destination, limits)

    assert sum(path.is_file() for path in destination.rglob("*")) == sum(
        not name.endswith("/") for name, _ in entries
    )


@pytest.mark.parametrize(
    ("entries", "limits", "message"),
    [
        pytest.param(
            [("a", b"12345"), ("b", b"678901")],
            ExtractionLimits(10, 100),
            _TOO_BIG,
            id="11-of-10-bytes->refused",
        ),
        pytest.param(
            [(name, b"") for name in "abcd"],
            ExtractionLimits(10, 3),
            _TOO_MANY,
            id="4-of-3-files->refused",
        ),
        pytest.param(
            [("a/b/c/d", b"")],
            ExtractionLimits(10, 3),
            _TOO_MANY,
            id="folders-implied-by-a-path-count->refused",
        ),
        pytest.param(
            [("a//b/c/d", b"")],
            ExtractionLimits(10, 3),
            _TOO_MANY,
            id="doubled-slash-hides-nothing->refused",
        ),
    ],
)
def test_an_archive_over_a_limit_writes_nothing(
    tmp_path: Path, entries: list[tuple[str, bytes]], limits: ExtractionLimits, message: str
) -> None:
    """The refusal comes before anything is created."""
    destination = tmp_path / "out"

    with pytest.raises(DownloadRefused) as refused:
        extract_zip(_zip(tmp_path / "a.zip", entries), destination, limits)

    assert (str(refused.value), destination.exists()) == (message, False)


@pytest.mark.parametrize(
    ("free", "allowed"),
    [pytest.param(10, True, id="fits->ok"), pytest.param(9, False, id="one-short->refused")],
)
def test_an_archive_must_fit_the_free_disk_space(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, free: int, allowed: bool
) -> None:
    """The size limit alone does not protect a small disk."""
    asked: list[Path] = []

    def _usage(path: Path) -> shutil._ntuple_diskusage:
        asked.append(path)
        return shutil._ntuple_diskusage(100, 100 - free, free)

    monkeypatch.setattr(shutil, "disk_usage", _usage)
    archive = _zip(tmp_path / "a.zip", [("a", b"1234567890")])
    destination = tmp_path / "out"

    if allowed:
        extract_zip(archive, destination, _ROOMY)
    else:
        with pytest.raises(DownloadRefused, match=f"^{_NO_SPACE}$"):
            extract_zip(archive, destination, _ROOMY)

    assert (destination.exists(), asked) == (allowed, [tmp_path])


def test_a_header_that_understates_the_size_cannot_get_past_the_limit(tmp_path: Path) -> None:
    """The limit trusts the declared sizes, which holds because no more than that is written."""
    archive = _zip(tmp_path / "a.zip", [("a", b"0" * 100_000)])
    data = bytearray(archive.read_bytes())
    central = data.index(b"PK\x01\x02")
    struct.pack_into("<I", data, central + 24, 5)
    archive.write_bytes(data)
    destination = tmp_path / "out"

    with pytest.raises(zipfile.BadZipFile):
        extract_zip(archive, destination, ExtractionLimits(10, 10))

    assert not destination.exists()


@pytest.mark.parametrize("existed", [True, False], ids=["existing->kept", "new->removed"])
def test_a_failed_extraction_removes_only_a_folder_it_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existed: bool
) -> None:
    """A full disk or a damaged archive leaves no half-made dataset, and loses no old one."""
    destination = tmp_path / "out"
    if existed:
        destination.mkdir()
        (destination / "old").write_text("kept")

    def _disk_full(self: zipfile.ZipFile, path: Path) -> None:
        (path / "partial").write_text("x")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(zipfile.ZipFile, "extractall", _disk_full)

    with pytest.raises(OSError, match="No space left"):
        extract_zip(_zip(tmp_path / "a.zip", [("a", b"1")]), destination, _ROOMY)

    assert (destination.exists(), (destination / "old").exists()) == (existed, existed)


def test_a_compression_bomb_is_refused_without_unpacking(tmp_path: Path) -> None:
    """A few hundred kilobytes that would become 256 MiB are turned away."""
    block = b"\0" * 1024**2
    path = tmp_path / "bomb.zip"
    with (
        zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive,
        archive.open("zeros", "w") as entry,
    ):
        for _ in range(256):
            entry.write(block)
    destination = tmp_path / "out"

    with pytest.raises(DownloadRefused):
        extract_zip(path, destination, ExtractionLimits(max_bytes=1024**2, max_entries=10))

    assert path.stat().st_size < 1024**2
    assert not destination.exists()


def test_many_small_files_unpack_within_budget(tmp_path: Path) -> None:
    """The checks stay cheap for a large image dataset."""
    count, budget_seconds = 5000, 30.0
    archive = _zip(tmp_path / "a.zip", [(f"c{i % 10}/{i}.jpg", b"x") for i in range(count)])
    started = time.perf_counter()

    extract_zip(archive, tmp_path / "out", ExtractionLimits(count, count + 10))

    assert time.perf_counter() - started < budget_seconds


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        pytest.param({}, ExtractionLimits(20 * 1024**3, 1_000_000), id="unset->defaults"),
        pytest.param(
            {
                "IMG_CLASSIFIER_MAX_EXTRACT_BYTES": "5",
                "IMG_CLASSIFIER_MAX_EXTRACT_ENTRIES": "2",
            },
            ExtractionLimits(5, 2),
            id="set->used",
        ),
    ],
)
def test_limits_come_from_the_environment(
    environment: Mapping[str, str], expected: ExtractionLimits
) -> None:
    """Both limits can be changed without a rebuild."""
    assert ExtractionLimits.from_environment(environment) == expected


@pytest.mark.parametrize(
    "name", ["IMG_CLASSIFIER_MAX_EXTRACT_BYTES", "IMG_CLASSIFIER_MAX_EXTRACT_ENTRIES"]
)
def test_a_limit_that_is_not_a_positive_number_is_refused(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """A typo must not switch a limit off."""
    monkeypatch.setenv(name, "0")

    with pytest.raises(DownloadRefused, match=f"^{name} must be a number above 0$"):
        ExtractionLimits.from_environment()


@pytest.mark.parametrize("exists", [False, True], ids=["new-directory", "reserved-directory"])
def test_exclusive_archive_destination(tmp_path: Path, exists: bool) -> None:
    """Only the first job may create and populate an exclusive extraction target."""
    archive = _zip(tmp_path / "a.zip", [("image.jpg", b"new")])
    target = tmp_path / "images"
    if exists:
        target.mkdir()
        with pytest.raises(FileExistsError):
            extract_zip(archive, target, _ROOMY, exclusive=True)
        assert list(target.iterdir()) == []
    else:
        extract_zip(archive, target, _ROOMY, exclusive=True)
        assert (target / "image.jpg").read_bytes() == b"new"
