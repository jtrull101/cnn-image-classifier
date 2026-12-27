"""Prove API startup reads the image's font index even with a fresh /tmp mount."""

import subprocess

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.image,
    pytest.mark.slow,
    pytest.mark.xdist_group("live_api"),
]
_TIMEOUT_SECONDS = 300
_PROBE = """
import io
import logging
import os
from pathlib import Path

logger = logging.getLogger("matplotlib.font_manager")
logger.setLevel(logging.DEBUG)
messages = io.StringIO()
logger.addHandler(logging.StreamHandler(messages))
import img_classifier_api
from matplotlib import pyplot

print("cache hit" if "Using fontManager instance from" in messages.getvalue() else "cache miss")
print(oct(Path(os.environ["MPLCONFIGDIR"]).stat().st_mode & 0o777))
figure = pyplot.figure()
figure.text(0.5, 0.5, "Classifier")
output = io.BytesIO()
figure.savefig(output, format="png")
pyplot.close(figure)
print(output.getvalue()[:4].hex())
"""


@pytest.mark.parametrize(
    "flags",
    [pytest.param((), id="writable"), pytest.param(("--read-only", "--tmpfs", "/tmp"), id="tmpfs")],
)
def test_font_index_is_reused(built_image: str, flags: tuple[str, ...]) -> None:
    """Keras loads the cached fonts before the first API request and can still plot."""
    result = subprocess.run(
        ["docker", "run", "--rm", *flags, "--entrypoint", "python", built_image, "-c", _PROBE],
        capture_output=True,
        check=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    assert result.stdout.splitlines()[-3:] == ["cache hit", "0o700", "89504e47"]
