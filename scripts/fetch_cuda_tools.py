"""Fetch NVIDIA's ptxas onto this machine so the GPU image can use XLA (``make cuda-tools``).

NVIDIA's license does not list ptxas as redistributable, so the published image leaves it out and
trains without XLA. Run this to download it yourself, from PyPI, under NVIDIA's license, into
``./cuda-tools``. ``make up`` then mounts it into the API container and XLA turns on.

The wheel is the one ``uv.lock`` pins for TensorFlow's CUDA dependencies, and its SHA-256 from the
lock is checked before anything is written.
"""

import hashlib
import io
import platform
import sys
import tomllib
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx


_ROOT = Path(__file__).parents[1]
_PACKAGE = "nvidia-cuda-nvcc-cu12"
_PTXAS_MEMBER = "nvidia/cuda_nvcc/bin/ptxas"
_DOWNLOAD_TIMEOUT_SECONDS = 300
_HASH_PREFIX = "sha256:"
_EXECUTABLE = 0o755
_LICENSE_URL = "https://docs.nvidia.com/cuda/eula/index.html"
_LINUX_WHEEL_MARKER = "manylinux"
_HTTPS = "https://"


class ChecksumError(ValueError):
    """The downloaded file does not match the checksum the lock records."""


@dataclass(frozen=True)
class LockedWheel:
    """A wheel pinned in uv.lock."""

    url: str
    sha256: str
    version: str


def _is_linux_wheel_for(url: str, machine: str) -> bool:
    """Whether a wheel URL names a Linux build for this CPU architecture."""
    filename = url.rsplit("/", 1)[-1]
    return _LINUX_WHEEL_MARKER in filename and machine in filename


def locked_wheel(lock_text: str, machine: str) -> LockedWheel:
    """The pinned nvcc wheel for this machine's architecture.

    Args:
        lock_text: Contents of uv.lock.
        machine: CPU architecture as `platform.machine()` reports it.

    Returns:
        The wheel's URL, SHA-256 and version.

    Raises:
        LookupError: The package or a wheel for this architecture is not in the lock.
    """
    packages = tomllib.loads(lock_text).get("package", [])
    package = next((p for p in packages if p.get("name") == _PACKAGE), None)
    if package is None:
        raise LookupError(f"{_PACKAGE} is not in the lock")
    wheel = next(
        (w for w in package.get("wheels", []) if _is_linux_wheel_for(w["url"], machine)), None
    )
    if wheel is None:
        raise LookupError(f"no {_PACKAGE} wheel for {machine}")
    return LockedWheel(
        url=wheel["url"],
        sha256=wheel["hash"].removeprefix(_HASH_PREFIX),
        version=package["version"],
    )


def verify_checksum(data: bytes, expected_sha256: str) -> None:
    """Raise unless the data hashes to the expected SHA-256."""
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected_sha256:
        raise ChecksumError(f"expected sha256 {expected_sha256}, got {actual}")


def fetch(
    lock_path: Path, destination: Path, machine: str, download: Callable[[str], bytes]
) -> Path:
    """Download, verify and unpack ptxas into `destination/bin/ptxas`.

    Nothing is written unless the checksum matches and the wheel holds ptxas. Only ptxas is kept.

    Args:
        lock_path: The uv.lock to read the pin from.
        destination: Folder to create (`bin/ptxas` goes inside).
        machine: CPU architecture as `platform.machine()` reports it.
        download: Returns the bytes at a URL; injected so tests need no network.

    Returns:
        The path of the new ptxas.

    Raises:
        ChecksumError: The download does not match the lock.
        FileNotFoundError: The wheel has no ptxas, for example after an upstream layout change.
    """
    wheel = locked_wheel(lock_path.read_text(encoding="utf-8"), machine)
    data = download(wheel.url)
    verify_checksum(data, wheel.sha256)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if _PTXAS_MEMBER not in archive.namelist():
            raise FileNotFoundError(f"{_PTXAS_MEMBER} is not in {wheel.url}")
        ptxas_bytes = archive.read(_PTXAS_MEMBER)
    target = destination / "bin" / "ptxas"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(ptxas_bytes)
    target.chmod(_EXECUTABLE)
    return target


def _download(url: str) -> bytes:
    """Read an HTTPS URL, with certificate checks on (httpx's default) and a timeout.

    Raises:
        ValueError: The URL is not HTTPS, so a changed lock cannot send us to a plaintext source.
    """
    if not url.startswith(_HTTPS):
        raise ValueError(f"refusing to download over anything but HTTPS: {url}")
    response = httpx.get(url, timeout=_DOWNLOAD_TIMEOUT_SECONDS, follow_redirects=True)
    response.raise_for_status()
    return response.content


def main(argv: list[str]) -> int:
    """Fetch ptxas into the folder in `argv` (default `./cuda-tools`); returns the exit code."""
    destination = Path(argv[0]) if argv else _ROOT / "cuda-tools"
    print(
        f"Fetching ptxas from {_PACKAGE}. By continuing you accept NVIDIA's license: {_LICENSE_URL}"
    )
    ptxas = fetch(_ROOT / "uv.lock", destination, platform.machine(), _download)
    print(f"Wrote {ptxas}. Run `make up`: the GPU stack now mounts it and XLA turns on.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
