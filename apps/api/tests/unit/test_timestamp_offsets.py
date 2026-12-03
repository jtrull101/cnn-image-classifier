"""Every date-time the API returns carries an offset, as ``format: date-time`` requires."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from img_classifier_api.app import app
from img_classifier_api.models.prediction import PredictionHistory
from img_classifier_api.routers import datasets, history, training

pytestmark = pytest.mark.unit

_NAIVE = datetime(2026, 1, 2, 3, 4, 5)
_MODELS: dict[str, type[BaseModel]] = {
    "DownloadJobResponse": datasets.DownloadJobResponse,
    "DownloadStatusResponse": datasets.DownloadStatusResponse,
    "ExportedPrediction": history.ExportedPrediction,
    "PredictionHistoryItem": history.PredictionHistoryItem,
    "TrainingJobResponse": training.TrainingJobResponse,
    "TrainingStatusResponse": training.TrainingStatusResponse,
}


def _date_time_fields() -> dict[str, list[str]]:
    """Every ``format: date-time`` property in the spec, by schema name."""
    found: dict[str, list[str]] = {}
    for name, schema in app.openapi()["components"]["schemas"].items():
        for field, prop in schema.get("properties", {}).items():
            if any(v.get("format") == "date-time" for v in [prop, *prop.get("anyOf", [])]):
                found.setdefault(name, []).append(field)
    return found


def _offset(text: str) -> timedelta | None:
    """The UTC offset written in an ISO timestamp."""
    return datetime.fromisoformat(text).utcoffset()


def test_every_model_with_a_date_time_is_covered() -> None:
    """A new date-time field in another model must be added to this table."""
    assert set(_date_time_fields()) == set(_MODELS)


@pytest.mark.parametrize("name", sorted(_MODELS))
@pytest.mark.parametrize(
    ("value", "offset"),
    [
        pytest.param(_NAIVE, timedelta(0), id="naive-is-utc"),
        pytest.param(_NAIVE.replace(tzinfo=UTC), timedelta(0), id="utc"),
        pytest.param(
            _NAIVE.replace(tzinfo=timezone(timedelta(hours=5))),
            timedelta(hours=5),
            id="offset-kept",
        ),
    ],
)
def test_date_time_fields_serialise_with_an_offset(
    name: str, value: datetime, offset: timedelta
) -> None:
    """A naive value is taken as UTC; an aware one keeps its offset."""
    model = _MODELS[name]
    fields = _date_time_fields()[name]
    instance = model.model_construct()
    for field in fields:
        model.__pydantic_validator__.validate_assignment(instance, field, value)
    body = instance.model_dump(mode="json", include=set(fields))

    assert {f: _offset(body[f]) for f in fields} == dict.fromkeys(fields, offset)


@pytest.mark.parametrize(
    ("route", "body", "runner"),
    [
        pytest.param(
            "/api/datasets/download/url",
            {"url": "https://example.com/a.zip"},
            "img_classifier_api.routers.datasets._run_url_download",
            id="download",
        ),
        pytest.param(
            "/api/training/start",
            {"dataset_path": "mine", "project_name": "p"},
            "img_classifier_api.routers.training.run_training_job",
            id="training",
        ),
    ],
)
def test_new_jobs_report_utc_times(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    route: str,
    body: dict[str, str],
    runner: str,
) -> None:
    """The creation time of a new job says it is UTC and is the current time."""
    monkeypatch.setenv("IMG_CLASSIFIER_WORKING_DIR", str(tmp_path))
    monkeypatch.delenv("IMG_CLASSIFIER_API_KEY", raising=False)
    (tmp_path / "datasets" / "mine").mkdir(parents=True)
    before = datetime.now(UTC)

    with patch(runner):
        created = TestClient(app).post(route, json=body).json()["created_at"]

    assert _offset(created) == timedelta(0)
    assert before <= datetime.fromisoformat(created) <= datetime.now(UTC)


@pytest.mark.parametrize("value", [_NAIVE, _NAIVE.replace(tzinfo=UTC), None])
def test_history_export_times_carry_an_offset(value: datetime | None) -> None:
    """The dictionary used for exports writes the offset too (SQLite drops it on read)."""
    record = PredictionHistory(timestamp=value, probabilities="{}")

    text = record.to_dict()["timestamp"]

    assert (text is None) if value is None else (_offset(text) == timedelta(0))
