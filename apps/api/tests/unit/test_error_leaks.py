"""Failures are logged in full but reach clients only as fixed messages."""

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from img_classifier_api.app import app
from img_classifier_api.routers import datasets as datasets_module
from img_classifier_api.routers import training as training_module
from img_classifier_api.routers.datasets import DownloadUrlRequest
from img_classifier_api.routers.training import TrainingJobRequest
from img_classifier_api.safe_download import DownloadRefused

pytestmark = pytest.mark.unit

_SECRET = "/srv/private/data.keras: INSERT INTO prediction_history"


@pytest.fixture
def client() -> TestClient:
    """A client that keeps server errors as responses."""
    return TestClient(app, raise_server_exceptions=False)


def _job(job_id: str) -> dict[str, Any]:
    """A queued job record, as both job stores create it."""
    return {
        "job_id": job_id,
        "status": "queued",
        "message": "queued",
        "dataset_name": None,
        "dataset_path": None,
        "error": None,
        "progress": 0.0,
        "created_at": datetime.now(UTC),
        "started_at": None,
        "completed_at": None,
    }


def test_a_model_load_failure_hides_its_cause(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """The cause goes to the log, not to the caller."""
    with (
        patch(
            "img_classifier_api.routers.models._get_allowed_model_dirs",
            return_value=[Path("/").resolve()],
        ),
        patch("img_classifier_api.app.model_manager.load_model", side_effect=OSError(_SECRET)),
        caplog.at_level(logging.ERROR),
    ):
        response = client.post("/api/v1/models/load", json={"model_path": "/m/model.keras"})

    assert (response.status_code, response.json()["detail"]) == (500, "Error loading model")
    assert _SECRET in caplog.text


def test_a_prediction_failure_hides_its_cause(client: TestClient) -> None:
    """Whatever TensorFlow or OpenCV raised stays on the server."""
    with patch(
        "img_classifier_api.routers.predictions._run_prediction", side_effect=OSError(_SECRET)
    ):
        response = client.post(
            "/api/v1/predict", files={"file": ("a.png", b"not-checked", "image/png")}
        )

    assert (response.status_code, response.json()["detail"]) == (500, "Prediction failed")


def test_a_dataset_analysis_failure_hides_its_cause(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The caller learns that analysis failed, not why."""
    monkeypatch.setenv("IMG_CLASSIFIER_WORKING_DIR", str(tmp_path))
    dataset = tmp_path / "datasets" / "scans"
    dataset.mkdir(parents=True)
    with patch("img_classifier_api.routers.training.DatasetDetector") as detector:
        detector.return_value.detect.side_effect = OSError(_SECRET)
        response = client.post("/api/v1/training/dataset-info", json={"dataset_path": "scans"})

    assert (response.status_code, response.json()["detail"]) == (500, "Failed to analyze dataset")


def test_a_history_sync_failure_hides_the_database_error(client: TestClient) -> None:
    """A database error can quote SQL and table names."""
    with patch(
        "img_classifier_api.routers.history.create_prediction",
        side_effect=SQLAlchemyError(_SECRET),
    ):
        response = client.post(
            "/api/v1/history/sync", json={"predictions": [{"image_name": "scan.png"}]}
        )

    assert response.json()["errors"] == [{"prediction": "scan.png", "error": "Could not be saved"}]


async def test_a_training_job_failure_hides_its_cause(tmp_path: Path) -> None:
    """The job's status is public; its cause is in the log."""
    training_module.training_jobs.add(
        "leak",
        training_module.TrainingStatusResponse.model_validate(
            {
                **_job("leak"),
                "current_epoch": None,
                "total_epochs": 5,
                "current_metrics": None,
                "final_results": None,
            }
        ),
    )

    with patch("img_classifier_api.routers.training.DatasetDetector") as detector:
        detector.return_value.detect.side_effect = OSError(_SECRET)
        await training_module.run_training_job(
            "leak", TrainingJobRequest(dataset_path=str(tmp_path), project_name="p")
        )

    assert training_module.training_jobs.get("leak").error == "Training failed"


@pytest.mark.parametrize(
    ("cause", "message"),
    [
        pytest.param(OSError(_SECRET), "Download failed", id="unexpected->generic"),
        pytest.param(
            DownloadRefused("The URL must use https"),
            "The URL must use https",
            id="refusal->its-own-message",
        ),
    ],
)
async def test_a_download_failure_shows_only_deliberate_messages(
    tmp_path: Path, cause: Exception, message: str
) -> None:
    """Refusals are written for the client; anything else is not."""
    datasets_module.download_jobs.add(
        "leak", datasets_module.DownloadStatusResponse.model_validate(_job("leak"))
    )

    with (
        patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path),
        patch("img_classifier_api.routers.datasets._download_file", side_effect=cause),
    ):
        await datasets_module._run_url_download(
            "leak", DownloadUrlRequest(url="https://example.com/d.zip")
        )

    assert datasets_module.download_jobs.get("leak").error == message
