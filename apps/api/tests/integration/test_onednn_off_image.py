"""The image predicts with TensorFlow's own CPU kernels, never oneDNN's.

TensorFlow turns oneDNN on by itself on CPUs with neural-network instructions such as AVX-VNNI.
oneDNN has no fast AVX2 kernel for the model's convolutions and runs its reference one (an i5-7500T
does the same when oneDNN is forced on): on an Intel Core Ultra 7 155H a prediction took 5.1 s,
against 0.05 s with oneDNN off. The image switches it off, so the model runs at the same speed on
every CPU. TensorFlow's own kernels still call oneDNN's plain matrix multiply (`gemm_api`).
"""

import subprocess

import pytest

# An uncached image build (1200 s budget in conftest.py) plus the runs below.
_IMAGE_BUILD_SECONDS = 1500
_RUN_TIMEOUT_SECONDS = 300

pytestmark = [
    pytest.mark.integration,
    pytest.mark.image,
    pytest.mark.slow,
    pytest.mark.serial,
    pytest.mark.xdist_group("live_api"),
    pytest.mark.timeout(_IMAGE_BUILD_SECONDS),
]

# A small convolutional model and one prediction; ONEDNN_VERBOSE logs each oneDNN primitive it runs.
_PREDICT_WITH_A_CONVOLUTION = """
import numpy as np
import tensorflow as tf

model = tf.keras.Sequential([
    tf.keras.Input((32, 32, 3)),
    tf.keras.layers.Conv2D(8, 3, activation="relu"),
    tf.keras.layers.GlobalAveragePooling2D(),
    tf.keras.layers.Dense(2, activation="softmax"),
])
model.predict(np.zeros((1, 32, 32, 3), dtype=np.float32), verbose=0)
print("predicted")
"""


def _run_python(image: str, script: str, environment: dict[str, str]) -> list[str]:
    """Runs `script` with the image's Python; the lines it and oneDNN print to standard output.

    TensorFlow's warnings go to standard error, so they can't be mistaken for the script's output.
    """
    flags = [flag for name, value in environment.items() for flag in ("-e", f"{name}={value}")]
    result = subprocess.run(
        ["docker", "run", "--rm", *flags, "--entrypoint", "python", image, "-c", script],
        check=True,
        capture_output=True,
        text=True,
        timeout=_RUN_TIMEOUT_SECONDS,
    )
    return result.stdout.splitlines()


def test_the_image_switches_onednn_off(built_image: str) -> None:
    """The setting is in the image itself, whatever CPU the test host has."""
    output = _run_python(
        built_image, "import os; print(os.environ.get('TF_ENABLE_ONEDNN_OPTS'))", {}
    )

    assert output[-1] == "0"


def test_a_prediction_runs_no_onednn_convolution(built_image: str) -> None:
    """With oneDNN's log on, a convolution prediction finishes without oneDNN's convolution."""
    output = _run_python(built_image, _PREDICT_WITH_A_CONVOLUTION, {"ONEDNN_VERBOSE": "1"})

    executed = [line for line in output if ",primitive,exec,cpu,convolution," in line]
    assert ("predicted" in output, executed) == (True, [])
