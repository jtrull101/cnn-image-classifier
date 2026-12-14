"""Fail unless every locked dependency has an allowed licence (``make licenses``).

The packages come from ``uv.lock`` (through ``uv export``) and each one's licence from the metadata
PyPI serves for that exact version, so the check needs no installed environment. A package passes
when its SPDX expression, its licence classifiers or its short legacy ``License`` field names an
allowed licence; dual-licensed packages pass if any option is allowed. Anything else fails unless
it is named in ``ALLOWED_BY_NAME`` with the reason it was reviewed. A named package that no longer
needs the exception fails too, so the list cannot go stale.
"""

import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import httpx


_PYPI_URL = "https://pypi.org/pypi/{name}/{version}/json"
_REQUEST_TIMEOUT_SECONDS = 30
_WORKERS = 8
_LEGACY_FIELD_MAX_LENGTH = 60
_UV_EXPORT = (
    *("uv", "export", "--frozen", "--all-groups", "--no-emit-workspace"),
    *("--no-hashes", "--no-header", "--quiet"),
)
_OR = " OR "
_AND = " AND "

ALLOWED = frozenset(
    {
        "0BSD",
        "Apache-2.0",
        "BSD",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "CC0-1.0",
        "ISC",
        "MIT",
        "MIT-0",
        "MIT-CMU",
        "MPL-2.0",
        "PSF-2.0",
        "Python-2.0",
        "Unlicense",
        "Zlib",
    }
)

# Classifier text and legacy `License` strings, mapped to the SPDX names above.
_ALIASES = {
    "mit license": "MIT",
    "mit": "MIT",
    "bsd license": "BSD",
    "bsd": "BSD",
    "3-clause bsd license": "BSD-3-Clause",
    "bsd 3-clause": "BSD-3-Clause",
    "apache software license": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "apache-2.0": "Apache-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "python software foundation license": "PSF-2.0",
    "isc license (iscl)": "ISC",
    "the unlicense (unlicense)": "Unlicense",
    "zlib/libpng license": "Zlib",
}

_NVIDIA_REASON = (
    "NVIDIA's CUDA runtime under NVIDIA's own terms, distributed only as listed in ADR 12 "
    "(docs/adr/0012-ship-only-the-cuda-files-nvidia-lists-and-train-without-xla.md)"
)
_NVIDIA_PACKAGES = (
    "nvidia-cublas-cu12",
    "nvidia-cuda-cccl-cu12",
    "nvidia-cuda-cupti-cu12",
    "nvidia-cuda-nvcc-cu12",
    "nvidia-cuda-nvrtc-cu12",
    "nvidia-cuda-runtime-cu12",
    "nvidia-cudnn-cu12",
    "nvidia-cufft-cu12",
    "nvidia-curand-cu12",
    "nvidia-cusolver-cu12",
    "nvidia-cusparse-cu12",
    "nvidia-nccl-cu12",
    "nvidia-nvjitlink-cu12",
    "nvidia-nvshmem-cu12",
)

ALLOWED_BY_NAME: Mapping[str, str] = {
    **dict.fromkeys(_NVIDIA_PACKAGES, _NVIDIA_REASON),
    "text-unidecode": (
        "Artistic-1.0-Perl OR GPL-2.0-or-later, dual-licensed; we use it under the Artistic "
        "option. Only the Playwright end-to-end tests pull it in (python-slugify)"
    ),
    "namex": "Apache-2.0 per its LICENSE file; PyPI metadata is empty. Keras depends on it",
    "wrapt": (
        "BSD-2-Clause per its LICENSE file; PyPI metadata is a copyright line. "
        "TensorFlow depends on it"
    ),
}


@dataclass(frozen=True)
class LicenceInfo:
    """What PyPI says about one release's licence."""

    expression: str | None
    licence: str | None
    classifiers: tuple[str, ...]


@dataclass(frozen=True)
class Failure:
    """One package the gate rejects, with why."""

    name: str
    detail: str


def _normalise(name: str) -> str:
    """The canonical form of a package name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _token_allowed(token: str) -> bool:
    """Whether a single licence name is allowed, after alias mapping."""
    stripped = token.strip()
    return _ALIASES.get(stripped.lower(), stripped) in ALLOWED


def _expression_allowed(expression: str) -> bool:
    """Evaluate `A OR B AND C`: OR needs one allowed side, AND all; parentheses fail closed."""
    if "(" in expression or " WITH " in expression:
        return False
    return any(
        all(_token_allowed(term) for term in option.split(_AND)) for option in expression.split(_OR)
    )


def _classifier_name(classifier: str) -> str:
    """The licence part of a `License :: OSI Approved :: X` classifier."""
    return classifier.rsplit("::", 1)[-1].strip()


def is_allowed(info: LicenceInfo) -> bool:
    """Whether any of the package's licence statements names an allowed licence."""
    if info.expression and _expression_allowed(info.expression):
        return True
    if any(_token_allowed(_classifier_name(c)) for c in info.classifiers):
        return True
    legacy = (info.licence or "").strip()
    return 0 < len(legacy) <= _LEGACY_FIELD_MAX_LENGTH and _expression_allowed(legacy)


def locked_packages(requirements: str) -> dict[str, str]:
    """Pinned `name==version` pairs from `uv export` output, names normalised."""
    pairs = re.findall(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;]+)", requirements, re.MULTILINE)
    return {_normalise(name): version for name, version in pairs}


def _describe(info: LicenceInfo) -> str:
    """The licence statements, as one line for the report."""
    parts = [info.expression or "", info.licence or "", *info.classifiers]
    return (
        "; ".join(part for part in parts if part)[: _LEGACY_FIELD_MAX_LENGTH * 2] or "none declared"
    )


def check(
    packages: Mapping[str, str],
    fetch: Callable[[str, str], LicenceInfo],
    by_name: Mapping[str, str],
) -> list[Failure]:
    """Every package that fails the gate, plus every exception that is no longer needed.

    Args:
        packages: Locked package names mapped to versions.
        fetch: Returns a release's licence metadata; injected so tests need no network.
        by_name: Packages allowed whatever their licence, each mapped to the reason.

    Returns:
        The failures; empty means the gate passes.
    """
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        infos = dict(
            zip(packages, pool.map(lambda n: fetch(n, packages[n]), packages), strict=True)
        )
    failures: list[Failure] = []
    for name, info in infos.items():
        allowed = is_allowed(info)
        if name in by_name and allowed:
            failures.append(Failure(name, "exception no longer needed"))
        elif name not in by_name and not allowed:
            failures.append(Failure(name, _describe(info)))
    failures.extend(
        Failure(name, "exception no longer needed") for name in by_name if name not in packages
    )
    return failures


def fetch_from_pypi(name: str, version: str) -> LicenceInfo:
    """Read a release's licence metadata from PyPI over HTTPS."""
    response = httpx.get(
        _PYPI_URL.format(name=name, version=version), timeout=_REQUEST_TIMEOUT_SECONDS
    )
    response.raise_for_status()
    info = response.json()["info"]
    return LicenceInfo(
        expression=info.get("license_expression"),
        licence=info.get("license"),
        classifiers=tuple(c for c in info.get("classifiers") or [] if c.startswith("License ::")),
    )


def main() -> int:
    """Check the locked dependencies; returns the exit code."""
    exported = subprocess.run(
        [*_UV_EXPORT],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    packages = locked_packages(exported)
    failures = check(packages, fetch_from_pypi, ALLOWED_BY_NAME)
    for failure in sorted(failures, key=lambda f: f.name):
        print(f"{failure.name}: {failure.detail}", file=sys.stderr)
    print(f"Licences checked: {len(packages)} packages, {len(failures)} failing")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
