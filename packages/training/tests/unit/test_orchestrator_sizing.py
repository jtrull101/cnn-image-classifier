"""The orchestrator sizes every model it trains to the hardware."""

import pytest
from img_classifier_config import ArchitectureComplexity, BaseConfig
from img_classifier_models.hardware import Hardware, HardwareKind

from img_classifier_training import TrainingOrchestrator

pytestmark = pytest.mark.unit


def _orchestrator(hardware: Hardware | None, tmp_path) -> TrainingOrchestrator:
    config = BaseConfig(working_dir=tmp_path, image_size=(128, 128), batch_size=64)
    return TrainingOrchestrator(config, hardware_probe=lambda: hardware)


def test_a_config_is_shrunk_to_fit(tmp_path) -> None:
    sized = _orchestrator(Hardware(HardwareKind.GPU, 0), tmp_path).sized_to_hardware(
        BaseConfig(working_dir=tmp_path, batch_size=64)
    )
    assert sized.batch_size == 1
    assert sized.model_dump()["architecture_complexity"] == ArchitectureComplexity.SIMPLE


def test_unknown_hardware_keeps_the_settings(tmp_path) -> None:
    config = BaseConfig(working_dir=tmp_path, batch_size=64)
    assert _orchestrator(None, tmp_path).sized_to_hardware(config) is config
