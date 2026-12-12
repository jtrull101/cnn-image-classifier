"""The API uses a GPU when TensorFlow can see one and falls back to the CPU when it cannot."""

from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

from img_classifier_api.app import app
from img_classifier_api.compute_device import (
    ComputeDevice,
    ComputeDeviceError,
    DeviceKind,
    RealTensorFlowDevices,
    configure_compute_device,
)

pytestmark = pytest.mark.unit

_VARIABLE = "IMG_CLASSIFIER_DEVICE"
_GPU = "/physical_device:GPU:0"


@dataclass
class FakeTensorFlowConfig:
    """Records what the API asks TensorFlow to do, without touching any hardware."""

    gpus: tuple[str, ...] = ()
    growth: dict[str, bool] = field(default_factory=dict)
    visible: tuple[str, ...] | None = None
    growth_error: RuntimeError | None = None

    def list_physical_devices(self, device_type: str) -> list[str]:
        """The GPUs the machine has."""
        assert device_type == "GPU"
        return list(self.gpus)

    def set_memory_growth(self, device: str, enabled: bool) -> None:
        """Remember the memory growth request, or fail like TensorFlow does once initialised."""
        if self.growth_error:
            raise self.growth_error
        self.growth[device] = enabled

    def set_visible_devices(self, devices: list[str], device_type: str) -> None:
        """Remember which devices TensorFlow may use."""
        assert device_type == "GPU"
        self.visible = tuple(devices)

    def get_visible_devices(self, device_type: str) -> list[str]:
        """The GPUs TensorFlow may use."""
        assert device_type == "GPU"
        return list(self.gpus if self.visible is None else self.visible)


@pytest.mark.parametrize(
    ("environment", "gpus", "kind", "count"),
    [
        pytest.param({}, (_GPU,), DeviceKind.GPU, 1, id="unset+gpu->gpu"),
        pytest.param({}, (), DeviceKind.CPU, 0, id="unset+no-gpu->cpu"),
        pytest.param({_VARIABLE: "auto"}, (_GPU,), DeviceKind.GPU, 1, id="auto+gpu->gpu"),
        pytest.param({_VARIABLE: " AUTO "}, (_GPU,), DeviceKind.GPU, 1, id="padded-auto->gpu"),
        pytest.param({_VARIABLE: ""}, (_GPU,), DeviceKind.GPU, 1, id="blank+gpu->gpu"),
        pytest.param({_VARIABLE: "cpu"}, (_GPU,), DeviceKind.CPU, 0, id="cpu+gpu->cpu"),
        pytest.param({_VARIABLE: "cpu"}, (), DeviceKind.CPU, 0, id="cpu+no-gpu->cpu"),
        pytest.param({}, (_GPU, "/physical_device:GPU:1"), DeviceKind.GPU, 2, id="two-gpus->2"),
    ],
)
def test_the_device_follows_the_setting_and_the_hardware(
    environment: Mapping[str, str], gpus: tuple[str, ...], kind: DeviceKind, count: int
) -> None:
    """GPU is the default when there is one; `cpu` always wins."""
    device = configure_compute_device(environment, FakeTensorFlowConfig(gpus=gpus))

    assert device == ComputeDevice(kind=kind, gpu_count=count)


def test_gpu_memory_is_not_reserved_up_front() -> None:
    """Growth lets several processes (workers, tests) share one card instead of crashing."""
    config = FakeTensorFlowConfig(gpus=(_GPU, "/physical_device:GPU:1"))

    configure_compute_device({}, config)

    assert config.growth == {_GPU: True, "/physical_device:GPU:1": True}


def test_cpu_mode_hides_the_gpus_from_tensorflow() -> None:
    """`cpu` must stop TensorFlow from using the card, not just report it."""
    config = FakeTensorFlowConfig(gpus=(_GPU,))

    configure_compute_device({_VARIABLE: "cpu"}, config)

    assert config.visible == ()
    assert config.growth == {}


def test_auto_mode_leaves_the_gpus_visible() -> None:
    """Hiding is only for `cpu`."""
    config = FakeTensorFlowConfig(gpus=(_GPU,))

    configure_compute_device({}, config)

    assert config.visible is None


@pytest.mark.parametrize("value", ["gpu", "cuda", "0", "maybe"])
def test_an_unknown_setting_stops_the_server(value: str) -> None:
    """A typo must not silently train on the wrong device, and the message lists the choices."""
    with pytest.raises(ComputeDeviceError, match=f"^{_VARIABLE} must be one of: auto, cpu$"):
        configure_compute_device({_VARIABLE: value}, FakeTensorFlowConfig(gpus=(_GPU,)))


def test_a_gpu_that_cannot_be_configured_stops_the_server() -> None:
    """TensorFlow refuses once it has started; that is a startup-order bug, not something to hide."""
    config = FakeTensorFlowConfig(gpus=(_GPU,), growth_error=RuntimeError("already initialised"))

    with pytest.raises(ComputeDeviceError, match="already initialised"):
        configure_compute_device({}, config)


def test_health_reports_the_device_in_use() -> None:
    """Operators can see from the outside which device the API trains and predicts on."""
    with TestClient(app) as client:
        body = client.get("/health").json()

    assert body["compute_device"] in {kind.value for kind in DeviceKind}
    assert isinstance(body["gpu_count"], int)


class _TensorFlowConfigSpy:
    """Stands in for ``tf.config``, recording each call the adapter makes."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def list_physical_devices(self, *args: object) -> list[str]:
        """Record the call and report two devices."""
        self.calls.append(("list_physical_devices", args))
        return ["first", "second"]

    def set_memory_growth(self, *args: object) -> None:
        """Record the call."""
        self.calls.append(("set_memory_growth", args))

    def set_visible_devices(self, *args: object) -> None:
        """Record the call."""
        self.calls.append(("set_visible_devices", args))

    def get_visible_devices(self, *args: object) -> list[str]:
        """Record the call and report one device."""
        self.calls.append(("get_visible_devices", args))
        return ["only"]


@pytest.fixture
def tf_config_spy(monkeypatch: pytest.MonkeyPatch) -> _TensorFlowConfigSpy:
    """Replace TensorFlow's device functions with a recorder for the duration of a test."""
    import tensorflow as tf

    spy = _TensorFlowConfigSpy()
    monkeypatch.setattr(tf.config, "list_physical_devices", spy.list_physical_devices)
    monkeypatch.setattr(tf.config.experimental, "set_memory_growth", spy.set_memory_growth)
    monkeypatch.setattr(tf.config, "set_visible_devices", spy.set_visible_devices)
    monkeypatch.setattr(tf.config, "get_visible_devices", spy.get_visible_devices)
    return spy


def test_the_real_adapter_lists_the_devices_of_the_type_asked_for(
    tf_config_spy: _TensorFlowConfigSpy,
) -> None:
    """It asks TensorFlow for exactly that type and passes the answer on."""
    found = RealTensorFlowDevices().list_physical_devices("GPU")

    assert (found, tf_config_spy.calls) == (
        ["first", "second"],
        [("list_physical_devices", ("GPU",))],
    )


@pytest.mark.parametrize("enabled", [True, False])
def test_the_real_adapter_sets_memory_growth_on_the_device_as_asked(
    tf_config_spy: _TensorFlowConfigSpy, enabled: bool
) -> None:
    """Both the device and the flag reach TensorFlow unchanged."""
    RealTensorFlowDevices().set_memory_growth("card", enabled)

    assert tf_config_spy.calls == [("set_memory_growth", ("card", enabled))]


def test_the_real_adapter_limits_the_visible_devices_of_a_type(
    tf_config_spy: _TensorFlowConfigSpy,
) -> None:
    """Both the list and the type reach TensorFlow unchanged."""
    RealTensorFlowDevices().set_visible_devices(["card"], "GPU")

    assert tf_config_spy.calls == [("set_visible_devices", (["card"], "GPU"))]


def test_the_real_adapter_reports_the_visible_devices_of_a_type(
    tf_config_spy: _TensorFlowConfigSpy,
) -> None:
    """It asks TensorFlow for exactly that type and passes the answer on."""
    found = RealTensorFlowDevices().get_visible_devices("GPU")

    assert (found, tf_config_spy.calls) == (["only"], [("get_visible_devices", ("GPU",))])
