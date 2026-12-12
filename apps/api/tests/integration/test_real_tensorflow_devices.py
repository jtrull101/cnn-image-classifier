"""The adapter around TensorFlow's device configuration does what the unit-test fake pretends.

Each case runs in a fresh interpreter: TensorFlow's device settings are process-wide and cannot
change once it has run something, so a shared process would make the cases depend on each other.
"""

import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

_TIMEOUT_SECONDS = 180

_PROGRAM = """
import json
from img_classifier_api.compute_device import RealTensorFlowDevices
devices = RealTensorFlowDevices()
{body}
"""


def _run(body: str) -> dict[str, object]:
    """Run ``body`` with a ``devices`` adapter in a fresh interpreter and return what it prints."""
    result = subprocess.run(
        [sys.executable, "-c", _PROGRAM.format(body=body)],
        check=True,
        capture_output=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_the_machine_and_the_visible_devices_agree_on_the_cpu() -> None:
    """Listing and visibility both report the CPU TensorFlow always has."""
    found = _run(
        'print(json.dumps({"physical": len(devices.list_physical_devices("CPU")),'
        ' "visible": len(devices.get_visible_devices("CPU"))}))'
    )

    assert (found["physical"], found["visible"]) == (1, 1)


def test_hiding_devices_removes_them_from_what_is_visible() -> None:
    """The type and the list both reach TensorFlow: an empty list hides every device of that type."""
    found = _run(
        'devices.set_visible_devices([], "CPU")\n'
        'print(json.dumps({"visible": len(devices.get_visible_devices("CPU")),'
        ' "physical": len(devices.list_physical_devices("CPU"))}))'
    )

    assert (found["visible"], found["physical"]) == (0, 1)


def test_memory_growth_is_refused_for_a_device_that_is_not_a_gpu() -> None:
    """The device reaches TensorFlow, which only allows growth on a GPU."""
    found = _run(
        "try:\n"
        '    devices.set_memory_growth(devices.list_physical_devices("CPU")[0], True)\n'
        '    outcome = "accepted"\n'
        "except ValueError as error:\n"
        "    outcome = str(error)\n"
        'print(json.dumps({"outcome": outcome}))'
    )

    assert "non-GPU" in str(found["outcome"])


def test_memory_growth_is_switched_on_for_every_gpu_there_is() -> None:
    """With a GPU, the setting is stored as asked; without one there is nothing to configure."""
    found = _run(
        "import tensorflow as tf\n"
        'gpus = devices.list_physical_devices("GPU")\n'
        "for gpu in gpus:\n"
        "    devices.set_memory_growth(gpu, True)\n"
        'print(json.dumps({"gpus": len(gpus),'
        ' "growth": [tf.config.experimental.get_memory_growth(g) for g in gpus]}))'
    )

    assert found["growth"] == [True] * int(str(found["gpus"]))
