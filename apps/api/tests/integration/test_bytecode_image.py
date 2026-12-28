"""Check the runtime uses the image's compiled inference dependencies."""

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
import sys

compiled = set()

def record(event, args):
    '''Track source compilation for inference modules during a real API import.'''
    if event == "compile" and str(args[1]).startswith(
        ("/app/site-packages/tensorflow/", "/app/site-packages/keras/")
    ):
        compiled.add(args[1])

sys.addaudithook(record)
import img_classifier_api.app
assert "tensorflow" in sys.modules and "keras" in sys.modules
print(len(compiled))
"""


@pytest.mark.parametrize(
    "flags",
    [pytest.param((), id="writable"), pytest.param(("--read-only", "--tmpfs", "/tmp"), id="tmpfs")],
)
def test_inference_bytecode_is_reused(built_image: str, flags: tuple[str, ...]) -> None:
    """Non-root API imports must not recompile TensorFlow or Keras on each launch."""
    result = subprocess.run(
        ["docker", "run", "--rm", *flags, "--entrypoint", "python", built_image, "-c", _PROBE],
        capture_output=True,
        check=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    assert result.stdout.splitlines()[-1] == "0"
