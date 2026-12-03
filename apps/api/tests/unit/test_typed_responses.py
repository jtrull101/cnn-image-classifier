"""The spec names the body of every 200 that used to be untyped, and the bodies match it."""

import csv
import io
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from img_classifier_api.app import app
from img_classifier_api.crud.predictions import create_prediction
from img_classifier_api.database import Base, get_db
from img_classifier_api.routers.analytics import AnalyticsSummaryResponse
from img_classifier_api.routers.history import ExportedPrediction, PredictionHistoryResponse

pytestmark = pytest.mark.unit

_REF = "#/components/schemas/"


def _content(path: str, method: str) -> dict[str, Any]:
    """The documented content of a route's 200 response."""
    return app.openapi()["paths"][path][method]["responses"]["200"]["content"]


@pytest.mark.parametrize(
    ("path", "method", "name"),
    [
        ("/api/analytics/summary", "get", "AnalyticsSummaryResponse"),
        ("/api/history", "get", "PredictionHistoryResponse"),
        ("/api/predict/batch", "post", "BatchPredictionResponse"),
    ],
)
def test_the_json_body_is_a_named_schema(path: str, method: str, name: str) -> None:
    """Generated clients get a type for the JSON answer."""
    assert _content(path, method)["application/json"]["schema"] == {"$ref": _REF + name}


@pytest.mark.parametrize("path", ["/api/analytics/summary", "/api/history"])
def test_the_html_fragment_is_declared_too(path: str) -> None:
    """The same routes answer HTMX with HTML."""
    assert _content(path, "get")["text/html"] == {"schema": {"type": "string"}}


def test_the_export_declares_both_formats() -> None:
    """JSON export is a list of records; CSV export is text."""
    content = _content("/api/history/export", "get")

    assert content["application/json"]["schema"]["items"] == {"$ref": _REF + "ExportedPrediction"}
    assert content["text/csv"] == {"schema": {"type": "string"}}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A client whose database holds one stored prediction."""
    monkeypatch.delenv("IMG_CLASSIFIER_API_KEY", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path}/p.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    with factory() as session:
        create_prediction(
            session,
            {
                "image_name": "a.jpg",
                "model_name": "m",
                "predicted_class": "cat",
                "confidence": 0.9,
                "probabilities": {"cat": 0.9, "dog": 0.1},
            },
        )

    def database() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = database
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db)
        engine.dispose()


@pytest.mark.parametrize(
    ("route", "shape"),
    [
        ("/api/analytics/summary", AnalyticsSummaryResponse),
        ("/api/history", PredictionHistoryResponse),
        ("/api/history/export", list[ExportedPrediction]),
    ],
)
def test_real_answers_match_the_declared_shape(client: TestClient, route: str, shape: Any) -> None:
    """The documented model accepts what the route really sends, with no extra keys lost."""
    body = client.get(route).json()
    adapter: TypeAdapter[Any] = TypeAdapter(shape)

    parsed = adapter.dump_python(adapter.validate_python(body, strict=False), mode="json")

    first = body[0] if isinstance(body, list) else body
    kept = parsed[0] if isinstance(parsed, list) else parsed
    assert set(first) == set(kept)


def test_csv_export_times_carry_an_offset(client: TestClient) -> None:
    """CSV rows say which zone their timestamp is in, like the JSON export."""
    text = client.get("/api/history/export", params={"export_format": "csv"}).text
    row = next(csv.DictReader(io.StringIO(text)))

    assert datetime.fromisoformat(row["timestamp"]).utcoffset() == timedelta(0)
