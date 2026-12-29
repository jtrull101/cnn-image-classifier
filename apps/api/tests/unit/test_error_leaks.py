"""Failures are logged in full but reach clients only as fixed messages."""

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import HTTPException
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


def test_a_history_sync_failure_hides_the_database_error(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """A database error can quote SQL and table names."""
    with patch(
        "img_classifier_api.crud.history_sync.prediction_record",
        side_effect=SQLAlchemyError(_SECRET),
    ) as save:
        response = client.post(
            "/api/v1/history/sync",
            json={
                "predictions": [
                    {
                        "image_name": "scan.png",
                        "model_name": "tiny",
                        "predicted_class": "cat",
                        "confidence": 1.0,
                        "probabilities": {"cat": 1.0},
                    }
                ]
            },
        )

    save.assert_called_once()
    assert _SECRET not in caplog.text
    assert "scan.png" not in caplog.text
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


@pytest.mark.parametrize(
    ("cause", "message"),
    [
        pytest.param(OSError(_SECRET), "Prediction failed", id="unexpected->generic"),
        pytest.param(
            HTTPException(400, "File must be an image"),
            "File must be an image",
            id="refusal->its-own-message",
        ),
    ],
)
def test_a_batch_item_failure_shows_only_deliberate_messages(
    client: TestClient, caplog: pytest.LogCaptureFixture, cause: Exception, message: str
) -> None:
    """One bad file is reported without what TensorFlow or OpenCV said about it."""
    with (
        patch("img_classifier_api.routers.predictions._run_prediction", side_effect=cause),
        caplog.at_level(logging.WARNING),
    ):
        response = client.post(
            "/api/v1/predict/batch", files=[("files", ("a.png", b"not-checked", "image/png"))]
        )

    assert response.json()["errors"] == [{"filename": "a.png", "error": message}]
    outcome = "refused" if isinstance(cause, HTTPException) else "failed"
    assert caplog.messages == [f"Batch item 1 {outcome}"]
    assert str(cause) not in caplog.text
    assert _SECRET not in caplog.text
    assert "a.png" not in caplog.text


@pytest.mark.parametrize(
    ("allowed", "status", "message"),
    [
        pytest.param(
            "/srv/models",
            403,
            "Model path is not within an allowed directory",
            id="outside->no-directory-list",
        ),
        pytest.param("/", 404, "Model file not found", id="missing->no-path"),
    ],
)
def test_a_refused_model_load_names_no_server_path(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    allowed: str,
    status: int,
    message: str,
) -> None:
    """Where models live on the server is for its log."""
    with (
        patch(
            "img_classifier_api.routers.models._get_allowed_model_dirs",
            return_value=[Path(allowed).resolve()],
        ),
        patch(
            "img_classifier_api.app.model_manager.load_model",
            side_effect=FileNotFoundError(_SECRET),
        ),
        caplog.at_level(logging.WARNING),
    ):
        response = client.post("/api/v1/models/load", json={"model_path": "/m/model.keras"})

    assert (response.status_code, response.json()["detail"]) == (status, message)
    assert (_SECRET if status == 404 else allowed) in caplog.text
