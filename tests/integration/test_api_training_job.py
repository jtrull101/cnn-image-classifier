"""Runs an API training job end to end, with a real dataset, model and filesystem."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from img_classifier_api.job_store import JobStore
from img_classifier_api.routers import training as training_module
from img_classifier_api.routers.training import (
    JobStatus,
    TrainingJobRequest,
    TrainingStatusResponse,
)


pytestmark = [pytest.mark.integration, pytest.mark.slow]


def _write_dataset(root: Path) -> None:
    rng = np.random.default_rng(seed=0)
    for split, count in (("train", 10), ("test", 6)):
        for label in ("cat", "dog"):
            folder = root / split / label
            folder.mkdir(parents=True)
            for index in range(count):
                pixels = rng.integers(0, 256, size=(32, 32, 3), dtype=np.uint8)
                Image.fromarray(pixels).save(folder / f"{index}.png")


def test_training_job_completes_and_reports_the_saved_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A finished job points at a model file that exists."""
    monkeypatch.setenv("IMG_CLASSIFIER_WORKING_DIR", str(tmp_path / "work"))
    dataset = tmp_path / "dataset"
    _write_dataset(dataset)
    job_id = "end-to-end"
    monkeypatch.setattr(training_module, "training_jobs", JobStore())
    training_module.training_jobs.add(
        job_id,
        TrainingStatusResponse(
            job_id=job_id,
            status=JobStatus.QUEUED,
            progress=0.0,
            current_epoch=None,
            total_epochs=1,
            current_metrics=None,
            final_results=None,
            error=None,
            created_at=datetime.now(UTC),
            started_at=None,
            completed_at=None,
        ),
    )
    request = TrainingJobRequest(
        dataset_path=str(dataset),
        project_name="end_to_end",
        num_epochs=1,
        batch_size=4,
        architecture_complexity="simple",
    )

    asyncio.run(training_module.run_training_job(job_id, request))

    job = training_module.training_jobs.get(job_id)
    assert job is not None
    assert job.status == JobStatus.COMPLETED, job.error
    assert job.final_results.model_path is not None
    assert Path(job.final_results.model_path).is_file()
    results = job.final_results
    assert results.test_accuracy == results.accuracy
    assert results.loss is not None and results.loss > 0
    # The epoch reached the job from Keras's training thread, through the event loop.
    assert job.current_epoch == 1
    assert job.current_metrics.epoch == 1
    assert job.current_metrics.val_accuracy is not None
