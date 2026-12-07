"""A dataset of class folders without train/test folders is refused with a clear message."""

from pathlib import Path

import pytest
from img_classifier_config import DatasetConfig

from img_classifier_data import ImageDataLoader

pytestmark = pytest.mark.unit


def _flat_dataset(root: Path) -> Path:
    """Create class folders with one file each directly under ``root/flat``."""
    dataset = root / "flat"
    for name in ("cats", "dogs"):
        (dataset / name).mkdir(parents=True)
        (dataset / name / "a.jpg").write_bytes(b"x")
    return dataset


def test_flat_class_folders_are_refused_naming_the_expected_layout(tmp_path: Path) -> None:
    """Preparing a dataset with no train/test folders raises an error that names the layout."""
    dataset = _flat_dataset(tmp_path)
    config = DatasetConfig(
        project_name="p",
        dataset_name="flat",
        data_path=dataset,
        working_dir=tmp_path / "work",
    )
    loader = ImageDataLoader(config)

    with pytest.raises(ValueError, match=r"train.*test"):
        loader.prepare_dataset()
