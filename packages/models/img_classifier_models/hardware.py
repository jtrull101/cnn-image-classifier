"""Read how much memory is free where training runs: a GPU, or RAM."""

import ctypes
import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import tensorflow as tf

logger = logging.getLogger(__name__)

_NVML_LIBRARY = "libnvidia-ml.so.1"
_KIBIBYTE = 1024
_AVAILABLE = b"MemAvailable:"


class HardwareKind(StrEnum):
    """Which memory training fills."""

    GPU = "gpu"
    CPU = "cpu"


@dataclass(frozen=True)
class Hardware:
    """The memory free for training."""

    kind: HardwareKind
    free_bytes: int


@dataclass(frozen=True)
class MemoryFiles:
    """Where Linux reports free RAM and the container's memory limit (cgroup v2)."""

    meminfo: Path = Path("/proc/meminfo")
    limit: Path = Path("/sys/fs/cgroup/memory.max")
    used: Path = Path("/sys/fs/cgroup/memory.current")


class _NvmlMemory(ctypes.Structure):
    """``nvmlMemory_t``."""

    _fields_ = [
        ("total", ctypes.c_ulonglong),
        ("free", ctypes.c_ulonglong),
        ("used", ctypes.c_ulonglong),
    ]


def _load_nvml() -> ctypes.CDLL:
    """The driver's management library, present wherever an NVIDIA GPU is usable."""
    return ctypes.CDLL(_NVML_LIBRARY)


def free_gpu_bytes(load: Callable[[], ctypes.CDLL] = _load_nvml) -> int | None:
    """Free memory of the fullest card, or None when NVML cannot say.

    The smallest of all cards is used because NVML numbers them differently from TensorFlow.
    """
    try:
        nvml = load()
    except OSError as error:
        logger.warning("Cannot load NVML, so GPU memory is unknown: %s", error)
        return None
    if nvml.nvmlInit_v2() != 0:
        logger.warning("NVML did not start, so GPU memory is unknown")
        return None
    try:
        count = ctypes.c_uint()
        if nvml.nvmlDeviceGetCount_v2(ctypes.byref(count)) != 0:
            return None
        free: list[int] = []
        for index in range(count.value):
            handle = ctypes.c_void_p()
            memory = _NvmlMemory()
            if nvml.nvmlDeviceGetHandleByIndex_v2(index, ctypes.byref(handle)) != 0:
                return None
            if nvml.nvmlDeviceGetMemoryInfo(handle, ctypes.byref(memory)) != 0:
                return None
            free.append(memory.free)
        return min(free, default=None)
    finally:
        nvml.nvmlShutdown()


def _read_int(path: Path) -> int | None:
    """The number in a cgroup file; None when absent or unlimited (``max``)."""
    try:
        return int(path.read_bytes())
    except (OSError, ValueError):
        return None


def _available_ram(meminfo: Path) -> int | None:
    """``MemAvailable`` in bytes."""
    try:
        lines = meminfo.read_bytes().splitlines()
        line = next(line for line in lines if line.startswith(_AVAILABLE))
        return int(line.split()[1]) * _KIBIBYTE
    except (OSError, ValueError, StopIteration):
        return None


def free_ram_bytes(files: MemoryFiles = MemoryFiles()) -> int | None:
    """RAM free for this process: the host's, capped by what its container may still take."""
    bounds = [_available_ram(files.meminfo)]
    limit, used = _read_int(files.limit), _read_int(files.used)
    if limit is not None and used is not None:
        bounds.append(max(limit - used, 0))
    return min((bound for bound in bounds if bound is not None), default=None)


def _tensorflow_has_gpu() -> bool:
    """Whether TensorFlow will train on a GPU (honours ``IMG_CLASSIFIER_DEVICE=cpu``)."""
    return bool(tf.config.get_visible_devices("GPU"))


def probe_hardware(
    has_gpu: Callable[[], bool] = _tensorflow_has_gpu,
    gpu_free: Callable[[], int | None] = free_gpu_bytes,
    ram_free: Callable[[], int | None] = free_ram_bytes,
) -> Hardware | None:
    """The memory free on the device training will use, or None when it cannot be read."""
    kind = HardwareKind.GPU if has_gpu() else HardwareKind.CPU
    free = gpu_free() if kind is HardwareKind.GPU else ram_free()
    return None if free is None else Hardware(kind, free)
