"""Build isolated classifier images for live and authenticated tests."""

import subprocess
import uuid
from collections.abc import Generator
from pathlib import Path

import pytest

_WEIGHT_FREE_BUILD_SECONDS = 1200


@pytest.fixture(scope="session")
def weight_free_image() -> Generator[str]:
    """Share the regular build's cached dependencies and own only the new tag."""
    tag = f"img-classifier-api:empty-{uuid.uuid4().hex}"
    subprocess.run(
        ["make", "image-without-models", f"EMPTY_IMAGE={tag}"],
        cwd=Path(__file__).resolve().parents[3],
        check=True,
        timeout=_WEIGHT_FREE_BUILD_SECONDS,
    )
    try:
        yield tag
    finally:
        subprocess.run(["docker", "image", "rm", tag], check=True, timeout=30)
