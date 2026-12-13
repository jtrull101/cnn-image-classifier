"""The built image trains and predicts on the GPU when the host has one, and on the CPU if not.

On a host without a GPU the same tests assert the CPU outcome, so the image's fallback is
proved there and its GPU path is proved wherever a GPU is present.
"""

import subprocess
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from pathlib import Path

import httpx
import pytest

# An uncached image build (1200 s budget in conftest.py) plus startup and the training run.
_IMAGE_BUILD_AND_START_SECONDS = 1500

# One xdist group keeps these on the worker that builds the session-scoped image.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.image,
    pytest.mark.slow,
    pytest.mark.serial,
    pytest.mark.xdist_group("live_api"),
    pytest.mark.timeout(_IMAGE_BUILD_AND_START_SECONDS),
]

_HEALTH_TIMEOUT_SECONDS = 10
_RUN_TIMEOUT_SECONDS = 600
_BYTES_PER_MIB = 2**20
# Where TensorFlow looks for ptxas inside the image; docker-compose.xla.yml mounts it here too.
_WORLD_READABLE = 0o755
_PTXAS_FOLDER = "/app/site-packages/nvidia/cuda_nvcc/bin"

# Trains the project's own model for two epochs through its compile step, predicts with it, and
# prints the GPU memory it used. The compile step matters: the image has no `ptxas`, so a model
# compiled with Keras's defaults (XLA on) fails here; `compile` turns XLA off unless ptxas is there.
_TRAIN_AND_PREDICT = """
import json
import os
import tempfile
from pathlib import Path
import numpy as np
import tensorflow as tf
from img_classifier_api.compute_device import RealTensorFlowDevices, configure_compute_device
from img_classifier_config import DatasetConfig
from img_classifier_models import SimpleCnn

device = configure_compute_device(os.environ, RealTensorFlowDevices())
rng = np.random.default_rng(0)
x = rng.random((64, 32, 32, 3), dtype=np.float32)
y = tf.keras.utils.to_categorical(rng.integers(0, 3, 64), 3)
config = DatasetConfig(working_dir=Path(tempfile.mkdtemp()), image_size=(32, 32), num_classes=3,
                       class_names=["a", "b", "c"])
network = SimpleCnn(config)
network.compile()
model = network.model
model.fit(x, y, epochs=2, batch_size=16, verbose=0)
probabilities = model.predict(x[:4], verbose=0)
peak = tf.config.experimental.get_memory_info("GPU:0")["peak"] if device.gpu_count else 0
print(json.dumps({"kind": device.kind.value, "peak_bytes": peak,
                  "rows_sum_to_one": bool(np.allclose(probabilities.sum(1), 1, atol=1e-3))}))
"""


def _health(base_url: str) -> dict[str, object]:
    """The JSON body of GET /health."""
    return httpx.get(f"{base_url}/health", timeout=_HEALTH_TIMEOUT_SECONDS).json()


def test_the_image_picks_the_gpu_on_its_own_when_there_is_one(
    start_api: Callable[[Mapping[str, str]], AbstractContextManager[str]], host_has_gpu: bool
) -> None:
    """No setting is needed: the default is the GPU when TensorFlow can see one."""
    with start_api({}) as base_url:
        body = _health(base_url)

    assert (body["compute_device"], body["gpu_count"] >= 1) == (
        ("gpu", True) if host_has_gpu else ("cpu", False)
    )


def test_cpu_can_be_forced_even_when_a_gpu_is_present(
    start_api: Callable[[Mapping[str, str]], AbstractContextManager[str]],
) -> None:
    """`IMG_CLASSIFIER_DEVICE=cpu` hides the GPU from TensorFlow."""
    with start_api({"IMG_CLASSIFIER_DEVICE": "cpu"}) as base_url:
        body = _health(base_url)

    assert (body["compute_device"], body["gpu_count"]) == ("cpu", 0)


def test_the_image_trains_and_predicts_on_the_device_it_reports(
    built_image: str, host_has_gpu: bool
) -> None:
    """A real training run and prediction use GPU memory when there is a GPU, none otherwise."""
    gpu_flags = ["--gpus", "all"] if host_has_gpu else []

    result = subprocess.run(
        ["docker", "run", "--rm", *gpu_flags, "--entrypoint", "python", built_image]
        + ["-c", _TRAIN_AND_PREDICT],
        check=True,
        capture_output=True,
        text=True,
        timeout=_RUN_TIMEOUT_SECONDS,
    )

    report = result.stdout.strip().splitlines()[-1]
    assert (report.count('"rows_sum_to_one": true'), '"kind": "gpu"' in report) == (1, host_has_gpu)
    assert ('"peak_bytes": 0' in report) is (not host_has_gpu)


def test_an_unknown_device_setting_stops_the_container_at_startup(built_image: str) -> None:
    """A typo fails fast and names the variable, instead of training on the wrong device."""
    result = subprocess.run(
        [
            *("docker", "run", "--rm"),
            *("-e", "IMG_CLASSIFIER_AUTH_DISABLED=true"),
            *("-e", "IMG_CLASSIFIER_DEVICE=cuda"),
            built_image,
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=_RUN_TIMEOUT_SECONDS,
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "IMG_CLASSIFIER_DEVICE must be one of" in output, output


@pytest.mark.parametrize("mounted", [False, True], ids=["image-alone->xla-off", "ptxas->xla-on"])
def test_xla_turns_on_only_when_ptxas_is_mounted_into_the_image(
    built_image: str, tmp_path: Path, mounted: bool
) -> None:
    """The image ships no ptxas; mounting one where TensorFlow looks is what enables XLA."""
    ptxas = tmp_path / "ptxas"
    ptxas.write_text("#!/bin/sh\n", encoding="utf-8")
    # The image runs as a non-root user, and pytest's temporary folders are private to the owner.
    tmp_path.chmod(_WORLD_READABLE)
    ptxas.chmod(_WORLD_READABLE)
    mount = ["-v", f"{tmp_path}:{_PTXAS_FOLDER}:ro"] if mounted else []

    result = subprocess.run(
        ["docker", "run", "--rm", *mount, "--entrypoint", "python", built_image]
        + ["-c", "from img_classifier_models import xla_compilation; print(xla_compilation())"],
        check=True,
        capture_output=True,
        text=True,
        timeout=_RUN_TIMEOUT_SECONDS,
    )

    assert result.stdout.strip().splitlines()[-1] == str(mounted)
