"""Reading how much memory is free, on a GPU or in RAM."""

import ctypes
from pathlib import Path

import pytest
import tensorflow as tf

from img_classifier_models.hardware import (
    Hardware,
    HardwareKind,
    MemoryFiles,
    free_gpu_bytes,
    free_ram_bytes,
    probe_hardware,
)

pytestmark = pytest.mark.unit


class FakeNvml:
    """NVML with a list of free bytes per card; ``fail`` names the call that errors."""

    def __init__(self, free: list[int], fail: str = "") -> None:
        self.free = free
        self.fail = fail
        self.shut_down = 0

    def _code(self, name: str) -> int:
        return 1 if name == self.fail else 0

    def nvmlInit_v2(self) -> int:
        return self._code("init")

    def nvmlShutdown(self) -> int:
        self.shut_down += 1
        return 0

    def nvmlDeviceGetCount_v2(self, count) -> int:
        count._obj.value = len(self.free)
        return self._code("count")

    def nvmlDeviceGetHandleByIndex_v2(self, index, handle) -> int:
        handle._obj.value = index + 1
        return self._code("handle")

    def nvmlDeviceGetMemoryInfo(self, handle, memory) -> int:
        memory._obj.free = self.free[handle.value - 1]
        return self._code("memory")


def test_the_tightest_card_sets_the_budget() -> None:
    nvml = FakeNvml([500, 200, 900])
    assert free_gpu_bytes(lambda: nvml) == 200
    assert nvml.shut_down == 1


@pytest.mark.parametrize("call", ["count", "handle", "memory"])
def test_an_nvml_error_means_unknown_and_still_shuts_down(call: str) -> None:
    nvml = FakeNvml([500], fail=call)
    assert free_gpu_bytes(lambda: nvml) is None
    assert nvml.shut_down == 1


def test_a_failed_start_means_unknown() -> None:
    nvml = FakeNvml([500], fail="init")
    assert free_gpu_bytes(lambda: nvml) is None
    assert nvml.shut_down == 0


def test_no_cards_means_unknown() -> None:
    assert free_gpu_bytes(lambda: FakeNvml([])) is None


def test_a_failed_start_is_logged(caplog) -> None:
    free_gpu_bytes(lambda: FakeNvml([500], fail="init"))
    assert caplog.messages == ["NVML did not start, so GPU memory is unknown"]


def test_the_driver_library_is_loaded_by_its_soname(monkeypatch) -> None:
    loaded: list[str] = []

    def cdll(name: str) -> FakeNvml:
        loaded.append(name)
        return FakeNvml([700])

    monkeypatch.setattr(ctypes, "CDLL", cdll)
    assert free_gpu_bytes() == 700
    assert loaded == ["libnvidia-ml.so.1"]


@pytest.mark.parametrize(("visible", "kind"), [(["gpu0"], "gpu"), ([], "cpu")])
def test_the_device_kind_follows_what_tensorflow_may_use(monkeypatch, visible, kind) -> None:
    asked: list[str] = []

    def visible_devices(device_type: str) -> list[str]:
        asked.append(device_type)
        return visible

    monkeypatch.setattr(tf.config, "get_visible_devices", visible_devices)
    probed = probe_hardware(gpu_free=lambda: 1, ram_free=lambda: 2)
    assert probed is not None
    assert probed.kind == kind
    assert asked == ["GPU"]


def test_a_missing_library_means_unknown(caplog) -> None:
    def load() -> ctypes.CDLL:
        raise OSError("cannot open shared object file")

    assert free_gpu_bytes(load) is None
    assert caplog.messages == [
        "Cannot load NVML, so GPU memory is unknown: cannot open shared object file"
    ]


def _files(tmp_path: Path, meminfo: str | None, limit: str | None, used: str | None) -> MemoryFiles:
    paths = [tmp_path / name for name in ("meminfo", "memory.max", "memory.current")]
    for path, text in zip(paths, (meminfo, limit, used), strict=True):
        if text is not None:
            path.write_text(text, encoding="utf-8")
    return MemoryFiles(*paths)


_MEMINFO = "MemTotal:  2000 kB\nMemAvailable:    1000 kB\n"


@pytest.mark.parametrize(
    ("meminfo", "limit", "used", "expected"),
    [
        (_MEMINFO, None, None, 1_024_000),
        (_MEMINFO, "max\n", "5\n", 1_024_000),
        (_MEMINFO, "500000\n", "100000\n", 400_000),
        (_MEMINFO, "9000000\n", "100000\n", 1_024_000),
        (_MEMINFO, "100\n", "500\n", 0),
        (_MEMINFO, "500000\n", None, 1_024_000),
        (None, "500000\n", "100000\n", 400_000),
        (None, None, None, None),
        ("MemTotal: 2000 kB\n", None, None, None),
        ("MemAvailable: lots\n", None, None, None),
    ],
)
def test_free_ram_is_capped_by_the_container_limit(
    tmp_path: Path, meminfo, limit, used, expected
) -> None:
    assert free_ram_bytes(_files(tmp_path, meminfo, limit, used)) == expected


@pytest.mark.parametrize(
    ("has_gpu", "gpu_free", "ram_free", "expected"),
    [
        (True, 10, 99, Hardware(HardwareKind.GPU, 10)),
        (False, 10, 99, Hardware(HardwareKind.CPU, 99)),
        (True, None, 99, None),
        (False, 10, None, None),
    ],
)
def test_the_probe_reads_the_device_training_runs_on(has_gpu, gpu_free, ram_free, expected) -> None:
    probed = probe_hardware(
        has_gpu=lambda: has_gpu, gpu_free=lambda: gpu_free, ram_free=lambda: ram_free
    )
    assert probed == expected
