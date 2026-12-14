"""The API is served under /api/v1; the old /api paths stay as deprecated aliases."""

import re
from collections.abc import Generator

import httpx
import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.types import Message, Receive, Scope, Send

from img_classifier_api.app import app
from img_classifier_api.database import get_db
from img_classifier_api.models.prediction import PredictionHistory
from img_classifier_api.versioning import (
    DeprecationMiddleware,
    is_deprecated_path,
    mount,
    successor,
)

pytestmark = pytest.mark.unit

_V1 = "/api/v1"
_LEGACY = "/api"
_DEPRECATION = "deprecation"
_LINK = "link"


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


def _documented_requests() -> list[tuple[str, str]]:
    """Each documented /api/v1 operation as (method, path with placeholder ids); no deletes."""
    return [
        (method.upper(), re.sub(r"\{[^}]+\}", "unknown", path))
        for path, item in app.openapi()["paths"].items()
        if path.startswith(f"{_V1}/")
        for method in item
        if method != "delete"
    ]


def test_every_documented_path_is_versioned() -> None:
    """No unversioned /api path is in the spec."""
    paths = app.openapi()["paths"]
    unversioned = [p for p in paths if p.startswith(f"{_LEGACY}/") and not p.startswith(f"{_V1}/")]
    assert unversioned == []
    assert any(p.startswith(f"{_V1}/") for p in paths)


@pytest.mark.parametrize(("method", "path"), _documented_requests())
def test_every_versioned_operation_is_also_served_on_the_deprecated_path(
    client: TestClient, method: str, path: str
) -> None:
    """The alias reaches the same handler: same status and body (apart from `instance`)."""
    current = client.request(method, path)
    legacy = client.request(method, path.replace(_V1, _LEGACY, 1))

    def body(response: httpx.Response) -> object:
        data = response.json() if response.content else None
        if isinstance(data, dict):
            data.pop("instance", None)
        return data

    assert (legacy.status_code, body(legacy)) == (current.status_code, body(current))
    assert legacy.headers[_DEPRECATION] == "true"


def test_a_versioned_path_answers_without_a_deprecation_header(client: TestClient) -> None:
    response = client.get(f"{_V1}/models")
    assert response.status_code == 200
    assert _DEPRECATION not in response.headers


def test_a_legacy_path_answers_the_same_and_says_it_is_deprecated(client: TestClient) -> None:
    current = client.get(f"{_V1}/models")
    legacy = client.get(f"{_LEGACY}/models")
    assert legacy.json() == current.json()
    assert legacy.headers[_DEPRECATION] == "true"
    assert legacy.headers[_LINK] == f'<{_V1}/models>; rel="successor-version"'


def test_a_legacy_error_still_carries_the_deprecation_header(client: TestClient) -> None:
    response = client.get(f"{_LEGACY}/training/status/missing")
    assert (response.status_code, response.headers[_DEPRECATION]) == (404, "true")
    assert response.headers["content-type"].startswith("application/problem+json")


def test_the_health_check_stays_unversioned(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert _DEPRECATION not in response.headers


@pytest.mark.parametrize(
    ("path", "deprecated"),
    [
        pytest.param("/api/models", True, id="legacy"),
        pytest.param("/api/v1/models", False, id="versioned"),
        pytest.param("/api/v1", False, id="version-root"),
        pytest.param("/api/v1x/models", True, id="not-the-version-prefix"),
        pytest.param("/health", False, id="health"),
        pytest.param("/api", False, id="api-root"),
        pytest.param("/static/api/x.js", False, id="elsewhere"),
    ],
)
def test_only_unversioned_api_paths_are_deprecated(path: str, deprecated: bool) -> None:
    assert is_deprecated_path(path) is deprecated


def test_the_successor_of_a_legacy_path_is_its_versioned_path() -> None:
    assert successor("/api/training/jobs/a") == "/api/v1/training/jobs/a"


async def test_a_non_http_scope_passes_through_unmarked() -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    async def receive() -> Message:
        return {}

    async def send(message: Message) -> None:
        return None

    await DeprecationMiddleware(inner)({"type": "websocket", "path": "/api/ws"}, receive, send)
    assert seen == ["websocket"]


async def test_a_response_without_a_header_list_still_gets_the_headers() -> None:
    sent: list[Message] = []

    async def bare(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 204})

    async def receive() -> Message:
        return {}

    async def collect(message: Message) -> None:
        sent.append(message)

    await DeprecationMiddleware(bare)({"type": "http", "path": "/api/x"}, receive, collect)
    assert dict(sent[0]["headers"]) == {
        b"deprecation": b"true",
        b"link": b'</api/v1/x>; rel="successor-version"',
    }


def test_mount_serves_a_router_under_the_version_and_as_an_undocumented_alias() -> None:
    calls: list[str] = []

    def dependency() -> None:
        calls.append("called")

    router = APIRouter()

    @router.get("/things")
    async def things() -> dict[str, str]:
        return {"ok": "yes"}

    small = FastAPI()
    mount(small, router, tags=["things"], dependencies=[Depends(dependency)])
    client = TestClient(small)

    assert list(small.openapi()["paths"]) == ["/api/v1/things"]
    assert small.openapi()["paths"]["/api/v1/things"]["get"]["tags"] == ["things"]
    assert client.get("/api/v1/things").json() == {"ok": "yes"}
    assert client.get("/api/things").json() == {"ok": "yes"}
    assert calls == ["called", "called"]
