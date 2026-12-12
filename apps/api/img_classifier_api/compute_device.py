"""Choose the device TensorFlow trains and predicts on: the GPU when there is one, else the CPU."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import tensorflow as tf

_VARIABLE = "IMG_CLASSIFIER_DEVICE"
_GPU = "GPU"


class DeviceKind(StrEnum):
    """Where TensorFlow runs the work."""

    GPU = "gpu"
    CPU = "cpu"


class DeviceMode(StrEnum):
    """What the operator asked for: `auto` uses a GPU when one is visible."""

    AUTO = "auto"
    CPU = "cpu"


class ComputeDeviceError(Exception):
    """The device setting is unusable, or TensorFlow refused to apply it."""


@dataclass(frozen=True)
class ComputeDevice:
    """The device in use and how many GPUs TensorFlow may use."""

    kind: DeviceKind
    gpu_count: int


class TensorFlowDevices[Device](Protocol):
    """The part of TensorFlow's device configuration this module needs.

    ``Device`` is whatever TensorFlow (or a test double) calls one device.
    """

    def list_physical_devices(self, device_type: str) -> list[Device]:
        """The devices of one type that the machine has."""
        ...

    def set_memory_growth(self, device: Device, enabled: bool) -> None:
        """Allocate GPU memory as needed instead of all of it at start."""
        ...

    def set_visible_devices(self, devices: list[Device], device_type: str) -> None:
        """Limit which devices of one type TensorFlow may use."""
        ...

    def get_visible_devices(self, device_type: str) -> list[Device]:
        """The devices of one type TensorFlow may use."""
        ...


class RealTensorFlowDevices:
    """TensorFlow's own device configuration."""

    def list_physical_devices(self, device_type: str) -> list[tf.config.PhysicalDevice]:
        """The devices of one type that the machine has."""
        return tf.config.list_physical_devices(device_type)

    def set_memory_growth(self, device: tf.config.PhysicalDevice, enabled: bool) -> None:
        """Allocate GPU memory as needed instead of all of it at start."""
        tf.config.experimental.set_memory_growth(device, enabled)

    def set_visible_devices(
        self, devices: list[tf.config.PhysicalDevice], device_type: str
    ) -> None:
        """Limit which devices of one type TensorFlow may use."""
        tf.config.set_visible_devices(devices, device_type)

    def get_visible_devices(self, device_type: str) -> list[tf.config.PhysicalDevice]:
        """The devices of one type TensorFlow may use."""
        return tf.config.get_visible_devices(device_type)


def device_mode(env: Mapping[str, str]) -> DeviceMode:
    """The mode set in ``env``; unset or blank means `auto`.

    Raises:
        ComputeDeviceError: when it is set to anything but `auto` or `cpu`.
    """
    raw = env.get(_VARIABLE, "").strip().lower()
    if not raw:
        return DeviceMode.AUTO
    try:
        return DeviceMode(raw)
    except ValueError:
        allowed = ", ".join(mode.value for mode in DeviceMode)
        raise ComputeDeviceError(f"{_VARIABLE} must be one of: {allowed}") from None


def describe_compute_device[Device](devices: TensorFlowDevices[Device]) -> ComputeDevice:
    """The device TensorFlow would use right now."""
    gpu_count = len(devices.get_visible_devices(_GPU))
    return ComputeDevice(DeviceKind.GPU if gpu_count else DeviceKind.CPU, gpu_count)


def configure_compute_device[Device](
    env: Mapping[str, str], devices: TensorFlowDevices[Device]
) -> ComputeDevice:
    """Apply the device setting and return the device now in use.

    Call it before TensorFlow first runs an operation; it cannot change the device afterwards.
    A GPU gets memory growth so several processes can share the card instead of the first one
    reserving all of it.

    Raises:
        ComputeDeviceError: for an unknown setting, or when TensorFlow refuses the configuration.
    """
    mode = device_mode(env)
    try:
        if mode is DeviceMode.CPU:
            devices.set_visible_devices([], _GPU)
        else:
            for gpu in devices.list_physical_devices(_GPU):
                devices.set_memory_growth(gpu, True)
    except RuntimeError as error:
        raise ComputeDeviceError(f"TensorFlow refused the device configuration: {error}") from error
    return describe_compute_device(devices)
