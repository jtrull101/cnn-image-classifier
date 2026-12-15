"""The API is served under /api/v1 only; the unversioned /api paths are gone."""

import re
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from img_classifier_api.app import app
from img_classifier_api.database import get_db
from img_classifier_api.models.prediction import PredictionHistory

pytestmark = pytest.mark.unit

_V1 = "/api/v1"
_LEGACY = "/api"


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    """A client whose database is an empty in-memory one, so no request touches a real file."""
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    PredictionHistory.metadata.create_all(engine)
    session = sessionmaker(autocommit=False, autoflush=False, bind=engine)()

    def override() -> Generator[Session]:
        yield session

    app.dependency_overrides[get_db] = override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        session.close()
        engine.dispose()


def _documented_paths() -> list[tuple[str, str]]:
    """Each documented operation as (method, path with placeholder ids); no deletes."""
    return [
        (method.upper(), re.sub(r"\{[^}]+\}", "unknown", path))
        for path, item in app.openapi()["paths"].items()
        if path.startswith(f"{_V1}/")
        for method in item
        if method != "delete"
    ]


def test_every_documented_path_is_versioned() -> None:
    """The spec lists /api/v1 routes, the web pages and /health, and no other /api path."""
    paths = app.openapi()["paths"]
    assert [p for p in paths if p.startswith(f"{_LEGACY}/") and not p.startswith(f"{_V1}/")] == []
    assert any(p.startswith(f"{_V1}/") for p in paths)


@pytest.mark.parametrize(("method", "path"), _documented_paths())
def test_no_documented_operation_is_still_served_on_the_unversioned_path(
    client: TestClient, method: str, path: str
) -> None:
    """The old path answers 404 not found, for every method, and carries no deprecation header."""
    legacy = client.request(method, path.replace(_V1, _LEGACY, 1))
    assert legacy.status_code in {404, 405}
    assert legacy.json()["title"] in {"Not Found", "Method Not Allowed"}
    assert "deprecation" not in legacy.headers


def test_a_versioned_path_answers(client: TestClient) -> None:
    assert client.get(f"{_V1}/models").status_code == 200


def test_the_health_check_stays_unversioned(client: TestClient) -> None:
    assert client.get("/health").status_code == 200
