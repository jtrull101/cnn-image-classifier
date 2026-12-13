"""`make cuda-tools` fetches NVIDIA's ptxas onto the user's own machine, checked and pinned."""

import hashlib
import io
import zipfile
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
from scripts.fetch_cuda_tools import (
    ChecksumError,
    LockedWheel,
    _download,
    fetch,
    locked_wheel,
    verify_checksum,
)


pytestmark = pytest.mark.unit

_PTXAS = b"\x7fELF fake ptxas"


def _wheel(members: dict[str, bytes]) -> bytes:
    """A wheel file (a zip) holding these members."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _lock(wheel: bytes) -> str:
    """A uv.lock with the nvcc package for three platforms plus an unrelated package."""
    digest = hashlib.sha256(wheel).hexdigest()
    return f"""
[[package]]
name = "numpy"
version = "2.0.0"
wheels = [
    {{ url = "https://example.test/numpy-2.0.0.whl", hash = "sha256:{"0" * 64}" }},
]

[[package]]
name = "nvidia-cuda-nvcc-cu12"
version = "12.9.86"
wheels = [
    {{ url = "https://example.test/nvcc-manylinux_x86_64.whl", hash = "sha256:{digest}" }},
    {{ url = "https://example.test/nvcc-manylinux_aarch64.whl", hash = "sha256:{"1" * 64}" }},
    {{ url = "https://example.test/nvcc-win_amd64.whl", hash = "sha256:{"2" * 64}" }},
]
"""


@pytest.mark.parametrize(
    ("machine", "expected_url"),
    [
        pytest.param("x86_64", "https://example.test/nvcc-manylinux_x86_64.whl", id="x86_64"),
        pytest.param("aarch64", "https://example.test/nvcc-manylinux_aarch64.whl", id="aarch64"),
    ],
)
def test_the_locked_wheel_for_this_machine_is_found(machine: str, expected_url: str) -> None:
    """The pin comes from uv.lock, so it moves with the TensorFlow upgrade and nowhere else."""
    wheel = locked_wheel(_lock(_wheel({})), machine)

    assert wheel.url == expected_url
    assert wheel.version == "12.9.86"


@pytest.mark.parametrize(
    ("machine", "message"),
    [
        pytest.param("riscv64", "no nvidia-cuda-nvcc-cu12 wheel for riscv64", id="no-wheel"),
    ],
)
def test_an_unsupported_machine_is_refused(machine: str, message: str) -> None:
    """No wheel, no guessing."""
    with pytest.raises(LookupError, match=message):
        locked_wheel(_lock(_wheel({})), machine)


def test_a_package_missing_from_the_lock_is_refused() -> None:
    """A lock without the package must not fall back to anything unpinned."""
    with pytest.raises(LookupError, match="nvidia-cuda-nvcc-cu12 is not in the lock"):
        locked_wheel("[[package]]\nname = 'numpy'\nversion = '2.0.0'\nwheels = []\n", "x86_64")


@pytest.mark.parametrize(
    ("data", "ok"),
    [
        pytest.param(b"payload", True, id="matching"),
        pytest.param(b"tampered", False, id="mismatching"),
    ],
)
def test_the_download_must_match_its_checksum(data: bytes, ok: bool) -> None:
    """A swapped or truncated download never reaches the disk."""
    expected = hashlib.sha256(b"payload").hexdigest()

    if ok:
        verify_checksum(data, expected)
    else:
        with pytest.raises(ChecksumError):
            verify_checksum(data, expected)


def test_fetch_extracts_only_ptxas(tmp_path: Path) -> None:
    """Nothing else from the wheel is kept: the rest stays out of reach of the image."""
    wheel = _wheel(
        {
            "nvidia/cuda_nvcc/bin/ptxas": _PTXAS,
            "nvidia/cuda_nvcc/nvvm/lib64/libnvvm.so": b"compiler",
            "nvidia/cuda_nvcc/include/crt/host_defines.h": b"header",
        }
    )
    lock = tmp_path / "uv.lock"
    lock.write_text(_lock(wheel), encoding="utf-8")
    destination = tmp_path / "cuda-tools"

    ptxas = fetch(lock, destination, "x86_64", lambda _url: wheel)

    assert ptxas == destination / "bin" / "ptxas"
    assert ptxas.read_bytes() == _PTXAS
    assert ptxas.stat().st_mode & 0o111
    assert [p.name for p in destination.rglob("*") if p.is_file()] == ["ptxas"]


def test_fetch_writes_nothing_when_the_checksum_fails(tmp_path: Path) -> None:
    """A bad download leaves the destination untouched."""
    wheel = _wheel({"nvidia/cuda_nvcc/bin/ptxas": _PTXAS})
    lock = tmp_path / "uv.lock"
    lock.write_text(_lock(wheel), encoding="utf-8")
    destination = tmp_path / "cuda-tools"

    with pytest.raises(ChecksumError):
        fetch(lock, destination, "x86_64", lambda _url: wheel + b"extra")

    assert not destination.exists()


def test_fetch_refuses_a_wheel_without_ptxas(tmp_path: Path) -> None:
    """A layout change upstream must fail loudly, not leave an empty folder that looks fine."""
    wheel = _wheel({"nvidia/cuda_nvcc/include/x.h": b"header"})
    lock = tmp_path / "uv.lock"
    lock.write_text(_lock(wheel), encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="nvidia/cuda_nvcc/bin/ptxas"):
        fetch(lock, tmp_path / "cuda-tools", "x86_64", lambda _url: wheel)


def test_locked_wheel_is_a_frozen_value() -> None:
    """The pin is immutable once read."""
    wheel = LockedWheel(url="https://example.test/a.whl", sha256="0" * 64, version="1")

    with pytest.raises(FrozenInstanceError):
        replace(wheel, url="https://example.test/b.whl").__setattr__("url", "x")


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("http://files.example.test/nvcc.whl", id="plain-http"),
        pytest.param("file:///etc/passwd", id="file-scheme"),
        pytest.param("ftp://files.example.test/nvcc.whl", id="ftp"),
    ],
)
def test_only_https_downloads_are_allowed(url: str) -> None:
    """The lock is trusted for the checksum, but a plaintext or local source is never fetched."""
    with pytest.raises(ValueError, match="HTTPS"):
        _download(url)
