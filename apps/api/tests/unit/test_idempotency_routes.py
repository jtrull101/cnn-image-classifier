"""The job-starting routes of the real app honour ``Idempotency-Key``; nothing else does."""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from img_classifier_api.app import app
from img_classifier_api.auth import require_creator_for_writes
from img_classifier_api.idempotency import IDEMPOTENCY_KEY_HEADER, REPLAYED_HEADER, IdempotencyStore
from img_classifier_api.routers import datasets as datasets_module
from img_classifier_api.routers import training as training_module

pytestmark = pytest.mark.unit

_KEYED = {
    "/api/v1/training/start",
    "/api/v1/datasets/download/url",
    "/api/v1/datasets/download/kaggle",
}
_URL_BODY = {"url": "https://example.com/data.zip"}


@pytest.fixture(autouse=True)
def _clean_state() -> Iterator[None]:
    """Fresh jobs and a fresh key store per test: the app's store lives as long as the process."""
    datasets_module.download_jobs.clear()
    training_module.training_jobs.clear()
    original = app.state.idempotency
    app.state.idempotency = IdempotencyStore()
    try:
        yield
    finally:
        app.state.idempotency = original


def _keyed_parameters() -> dict[str, list[str]]:
    """The header parameters each POST operation declares in the spec."""
    found: dict[str, list[str]] = {}
    for path, operations in app.openapi()["paths"].items():
        post = operations.get("post")
        if post is None:
            continue
        found[path] = [p["name"] for p in post.get("parameters", []) if p["in"] == "header"]
    return found


def test_exactly_the_job_starting_routes_declare_the_header() -> None:
    declared = {p for p, names in _keyed_parameters().items() if IDEMPOTENCY_KEY_HEADER in names}
    assert declared == _KEYED


def test_a_repeated_download_request_queues_one_job() -> None:
    client = TestClient(app)
    headers = {IDEMPOTENCY_KEY_HEADER: "dl-1"}
    with patch("img_classifier_api.routers.datasets._run_url_download"):
        first = client.post("/api/v1/datasets/download/url", json=_URL_BODY, headers=headers)
        second = client.post("/api/v1/datasets/download/url", json=_URL_BODY, headers=headers)
    assert second.json() == first.json()
    assert second.headers[REPLAYED_HEADER] == "true"
    assert len(datasets_module.download_jobs) == 1


def test_downloads_without_a_key_each_queue_a_job() -> None:
    client = TestClient(app)
    with patch("img_classifier_api.routers.datasets._run_url_download"):
        client.post("/api/v1/datasets/download/url", json=_URL_BODY)
        client.post("/api/v1/datasets/download/url", json=_URL_BODY)
    assert len(datasets_module.download_jobs) == 2


def test_a_repeated_training_request_starts_one_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IMG_CLASSIFIER_WORKING_DIR", str(tmp_path))
    (tmp_path / "datasets" / "mine" / "cats").mkdir(parents=True)
    body = {"dataset_path": str(tmp_path / "datasets" / "mine"), "project_name": "p"}
    headers = {IDEMPOTENCY_KEY_HEADER: "train-1"}
    client = TestClient(app)
    with patch("img_classifier_api.routers.training.run_training_job"):
        first = client.post("/api/v1/training/start", json=body, headers=headers)
        second = client.post("/api/v1/training/start", json=body, headers=headers)
    assert first.status_code == 200
    assert second.json() == first.json()
    assert len(training_module.training_jobs) == 1


def test_a_failed_training_request_does_not_burn_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IMG_CLASSIFIER_WORKING_DIR", str(tmp_path))
    body = {"dataset_path": str(tmp_path / "datasets" / "mine"), "project_name": "p"}
    headers = {IDEMPOTENCY_KEY_HEADER: "train-2"}
    client = TestClient(app)
    with patch("img_classifier_api.routers.training.run_training_job"):
        assert client.post("/api/v1/training/start", json=body, headers=headers).status_code == 404
        (tmp_path / "datasets" / "mine" / "cats").mkdir(parents=True)
        assert client.post("/api/v1/training/start", json=body, headers=headers).status_code == 200


def test_authentication_runs_before_a_stored_response_is_replayed() -> None:
    client = TestClient(app)
    headers = {IDEMPOTENCY_KEY_HEADER: "dl-auth"}
    with patch("img_classifier_api.routers.datasets._run_url_download"):
        assert (
            client.post(
                "/api/v1/datasets/download/url", json=_URL_BODY, headers=headers
            ).status_code
            == 200
        )

        def refuse() -> None:
            raise HTTPException(401, "Missing bearer token")

        app.dependency_overrides[require_creator_for_writes] = refuse
        try:
            refused = client.post("/api/v1/datasets/download/url", json=_URL_BODY, headers=headers)
        finally:
            app.dependency_overrides.pop(require_creator_for_writes, None)
    assert refused.status_code == 401
    assert REPLAYED_HEADER not in refused.headers
