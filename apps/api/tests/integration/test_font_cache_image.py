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


_CONCURRENT_PROBE = """
import os
import subprocess
import sys
from pathlib import Path

override = Path("/tmp/custom-fonts")
override.mkdir(mode=0o700)
marker = override / "owner"
marker.write_text("keep")
worker = '''
import img_classifier_api
from matplotlib import get_cachedir

print(get_cachedir(), flush=True)
input()
'''
processes = [
    subprocess.Popen(
        [sys.executable, "-c", worker],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    for env in (os.environ, os.environ, dict(os.environ, MPLCONFIGDIR=str(override)))
]
paths = [Path(process.stdout.readline().strip()) for process in processes]
private = paths[:2]
print("isolated", len(set(paths)) == len(paths))
print("private", all(path.parent == override.parent and path.stat().st_mode & 0o777 == 0o700
                     and any(path.glob("fontlist-v*.json")) for path in private))
print("override", paths[-1] == override)
for process in processes:
    process.communicate(input=chr(10))
    if process.returncode:
        sys.exit(process.returncode)
print("removed", all(not path.exists() for path in private))
print("preserved", marker.read_text() == "keep")
"""


def test_concurrent_font_cache_lifecycle(built_image: str) -> None:
    """Hold three workers live together and check ownership before and after shutdown."""
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--read-only",
            "--tmpfs",
            "/tmp",
            "--network",
            "none",
            "--entrypoint",
            "python",
            built_image,
            "-c",
            _CONCURRENT_PROBE,
        ],
        capture_output=True,
        check=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    assert result.stdout.splitlines() == [
        "isolated True",
        "private True",
        "override True",
        "removed True",
        "preserved True",
    ]
