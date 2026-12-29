"""``Idempotency-Key`` makes a retried job-starting request run once."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from classifier.v1 import classifier_pb2 as rpc
from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Response
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.types import Message, Receive, Scope, Send

from img_classifier_api.grpc_jobs import start_download, start_training
from img_classifier_api.idempotency import (
    IDEMPOTENCY_KEY_HEADER,
    REPLAYED_HEADER,
    IdempotencyMiddleware,
    IdempotencyStore,
    Reservation,
    StoredResponse,
    idempotency,
    install,
)
from img_classifier_api.job_store import JobStore
from img_classifier_api.openbao import KaggleCredentials
from img_classifier_api.problem import install as install_problem_errors
from img_classifier_api.routers import datasets, training
from img_classifier_api.routers.datasets import DownloadJobResponse, DownloadJobStatus

pytestmark = pytest.mark.unit

_KEY = {IDEMPOTENCY_KEY_HEADER: "retry-1"}
_BODY = {"name": "a"}


class _Job(BaseModel):
    job_id: str


class _App:
    """A tiny app shaped like the real one: router-level auth, a route-level idempotency check."""

    def __init__(self, store: IdempotencyStore | None = None) -> None:
        self.started: list[str] = []
        self.authorized = True
        self.gate: asyncio.Event | None = None
        self.entered = asyncio.Event()
        self.fail_with: Exception | None = None
        self.app = FastAPI()
        install_problem_errors(self.app)
        install(self.app, IdempotencyStore() if store is None else store)
        router = APIRouter()

        @router.post("/jobs", dependencies=[Depends(idempotency)])
        async def start(job: dict[str, str]) -> _Job:
            self.entered.set()
            if self.gate is not None:
                await self.gate.wait()
            if self.fail_with is not None:
                raise self.fail_with
            self.started.append(job["name"])
            return _Job(job_id=f"job-{len(self.started)}")

        @router.post("/created", status_code=201, dependencies=[Depends(idempotency)])
        async def created() -> _Job:
            self.started.append("created")
            return _Job(job_id="made")

        @router.post("/plain")
        async def plain() -> _Job:
            self.started.append("plain")
            return _Job(job_id=f"job-{len(self.started)}")

        def auth() -> None:
            if not self.authorized:
                raise HTTPException(401, "Missing bearer token")

        self.app.include_router(router, dependencies=[Depends(auth)])


@pytest.fixture
def rig() -> _App:
    return _App()


def test_a_retry_with_the_same_key_replays_the_first_response_and_runs_once(rig: _App) -> None:
    client = TestClient(rig.app)
    first = client.post("/jobs", json=_BODY, headers=_KEY)
    second = client.post("/jobs", json=_BODY, headers=_KEY)
    assert rig.started == ["a"]
    assert (second.status_code, second.json()) == (first.status_code, first.json())
    assert REPLAYED_HEADER not in first.headers
    assert second.headers[REPLAYED_HEADER] == "true"
    assert second.headers["content-type"] == first.headers["content-type"]


def test_a_replay_keeps_the_original_status_code(rig: _App) -> None:
    client = TestClient(rig.app)
    statuses = [client.post("/created", headers=_KEY).status_code for _ in range(2)]
    assert statuses == [201, 201]
    assert rig.started == ["created"]


def test_without_a_key_every_request_runs(rig: _App) -> None:
    client = TestClient(rig.app)
    client.post("/jobs", json=_BODY)
    client.post("/jobs", json=_BODY)
    assert rig.started == ["a", "a"]


def test_a_route_without_the_check_ignores_the_header(rig: _App) -> None:
    client = TestClient(rig.app)
    client.post("/plain", headers=_KEY)
    client.post("/plain", headers=_KEY)
    assert rig.started == ["plain", "plain"]


def test_different_keys_run_separately(rig: _App) -> None:
    client = TestClient(rig.app)
    client.post("/jobs", json=_BODY, headers={IDEMPOTENCY_KEY_HEADER: "one"})
    client.post("/jobs", json=_BODY, headers={IDEMPOTENCY_KEY_HEADER: "two"})
    assert rig.started == ["a", "a"]


def test_the_same_key_with_another_body_is_a_422_problem_and_does_not_run(rig: _App) -> None:
    client = TestClient(rig.app)
    client.post("/jobs", json=_BODY, headers=_KEY)
    response = client.post("/jobs", json={"name": "b"}, headers=_KEY)
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "idempotency_key_reused"
    assert response.json()["detail"] == "This Idempotency-Key was used for a different request"
    assert rig.started == ["a"]


@pytest.mark.parametrize(
    "key",
    [
        pytest.param("", id="empty"),
        pytest.param("has space", id="space"),
        pytest.param("tab\tkey", id="control-character"),
        pytest.param("café", id="non-ascii"),
        pytest.param("k" * 256, id="too-long"),
    ],
)
def test_a_malformed_key_is_a_400_problem(rig: _App, key: str) -> None:
    response = TestClient(rig.app).post(
        "/jobs", json=_BODY, headers={IDEMPOTENCY_KEY_HEADER: key.encode()}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "idempotency_key_invalid"
    assert response.json()["detail"] == (
        "Idempotency-Key must be 1 to 255 printable ASCII characters"
    )
    assert rig.started == []


def test_the_longest_allowed_key_works(rig: _App) -> None:
    client = TestClient(rig.app)
    headers = {IDEMPOTENCY_KEY_HEADER: "k" * 255}
    client.post("/jobs", json=_BODY, headers=headers)
    client.post("/jobs", json=_BODY, headers=headers)
    assert rig.started == ["a"]


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(HTTPException(404, "no dataset"), id="404"),
        pytest.param(HTTPException(503, "later"), id="503"),
        pytest.param(RuntimeError("boom"), id="unhandled"),
    ],
)
def test_a_failed_request_is_not_stored_so_the_retry_runs(rig: _App, failure: Exception) -> None:
    client = TestClient(rig.app, raise_server_exceptions=False)
    rig.fail_with = failure
    assert client.post("/jobs", json=_BODY, headers=_KEY).status_code >= 400
    rig.fail_with = None
    retry = client.post("/jobs", json=_BODY, headers=_KEY)
    assert retry.status_code == 200
    assert REPLAYED_HEADER not in retry.headers
    assert rig.started == ["a"]


def test_an_invalid_body_is_not_stored(rig: _App) -> None:
    client = TestClient(rig.app)
    assert client.post("/jobs", json=["not", "a", "dict"], headers=_KEY).status_code == 422
    assert client.post("/jobs", json=_BODY, headers=_KEY).status_code == 200


def test_an_unauthenticated_caller_is_refused_and_never_sees_a_stored_response(rig: _App) -> None:
    client = TestClient(rig.app)
    client.post("/jobs", json=_BODY, headers=_KEY)
    rig.authorized = False
    response = client.post("/jobs", json=_BODY, headers=_KEY)
    assert response.status_code == 401
    assert REPLAYED_HEADER not in response.headers
    assert rig.started == ["a"]


def test_an_unauthenticated_request_does_not_reserve_the_key(rig: _App) -> None:
    client = TestClient(rig.app)
    rig.authorized = False
    client.post("/jobs", json=_BODY, headers=_KEY)
    rig.authorized = True
    assert client.post("/jobs", json=_BODY, headers=_KEY).status_code == 200
    assert rig.started == ["a"]


async def test_a_repeat_while_the_first_is_running_is_a_409_and_the_first_still_finishes() -> None:
    rig = _App()
    rig.gate = asyncio.Event()
    transport = httpx.ASGITransport(app=rig.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        first = asyncio.create_task(client.post("/jobs", json=_BODY, headers=_KEY))
        await rig.entered.wait()
        repeat = await client.post("/jobs", json=_BODY, headers=_KEY)
        assert repeat.status_code == 409
        assert repeat.json()["code"] == "idempotency_request_in_progress"
        assert repeat.json()["detail"] == "A request with this Idempotency-Key is still running"
        rig.gate.set()
        assert (await first).status_code == 200
        replay = await client.post("/jobs", json=_BODY, headers=_KEY)
    assert replay.headers[REPLAYED_HEADER] == "true"
    assert rig.started == ["a"]


async def test_many_concurrent_retries_run_the_work_once() -> None:
    rig = _App()
    rig.gate = asyncio.Event()
    transport = httpx.ASGITransport(app=rig.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        tasks = [
            asyncio.create_task(client.post("/jobs", json=_BODY, headers=_KEY)) for _ in range(100)
        ]
        await rig.entered.wait()
        rig.gate.set()
        responses = await asyncio.gather(*tasks)
    assert rig.started == ["a"]
    statuses = sorted(r.status_code for r in responses)
    assert statuses.count(200) >= 1
    assert set(statuses) <= {200, 409}


def test_a_response_too_large_to_keep_is_not_stored() -> None:
    rig = _App(IdempotencyStore(max_response_bytes=10))
    client = TestClient(rig.app)
    client.post("/jobs", json=_BODY, headers=_KEY)
    client.post("/jobs", json=_BODY, headers=_KEY)
    assert rig.started == ["a", "a"]


def test_a_response_without_a_content_type_is_replayed_without_one() -> None:
    rig = _App()

    @rig.app.post("/bare", dependencies=[Depends(idempotency)])
    async def bare() -> Response:
        return Response(content=b"ok")

    client = TestClient(rig.app)
    first = client.post("/bare", headers=_KEY)
    second = client.post("/bare", headers=_KEY)
    assert "content-type" not in first.headers
    assert second.headers[REPLAYED_HEADER] == "true"
    assert "content-type" not in second.headers
    assert second.content == b"ok"


def test_a_response_exactly_at_the_size_limit_is_kept_and_one_byte_more_is_not() -> None:
    body = b'{"job_id":"job-1"}'
    kept = _App(IdempotencyStore(max_response_bytes=len(body)))
    dropped = _App(IdempotencyStore(max_response_bytes=len(body) - 1))
    for rig in (kept, dropped):
        client = TestClient(rig.app)
        client.post("/jobs", json=_BODY, headers=_KEY)
        client.post("/jobs", json=_BODY, headers=_KEY)
    assert kept.started == ["a"]
    assert dropped.started == ["a", "a"]


def test_a_response_started_without_a_header_list_still_completes_the_key() -> None:
    store = IdempotencyStore()
    slot = ("POST", "/raw", "k")
    reservation = store.begin(slot, "f")
    assert isinstance(reservation, Reservation)

    async def raw(scope: Scope, receive: Receive, send: Send) -> None:
        scope["state"] = {"idempotency": reservation}
        await send({"type": "http.response.start", "status": 202})
        await send({"type": "http.response.body", "body": b"ab", "more_body": True})
        await send({"type": "http.response.body"})

    async def receive() -> Message:
        raise AssertionError("not called")

    async def send(message: Message) -> None:
        return None

    asyncio.run(IdempotencyMiddleware(raw)({"type": "http"}, receive, send))
    assert store.begin(slot, "f") == StoredResponse(202, b"ab", "")


def test_the_middleware_passes_other_scopes_through() -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    async def no_receive() -> Message:
        raise AssertionError("not called")

    async def no_send(message: Message) -> None:
        raise AssertionError("not called")

    asyncio.run(IdempotencyMiddleware(inner)({"type": "websocket"}, no_receive, no_send))
    assert seen == ["websocket"]


async def test_grpc_replays_http_receipt_while_work_runs() -> None:
    """A sent receipt is available to another transport before background work finishes."""
    store = IdempotencyStore()
    app = FastAPI()
    install(app, store)
    url = "https://example.test/archive.zip"
    replays: list[rpc.StartDownloadResponse] = []

    async def download() -> None:
        """Retry inside the background task, after the final send but before app return."""
        request = rpc.StartDownloadRequest(url=url, idempotency_key=_KEY[IDEMPOTENCY_KEY_HEADER])
        async with asyncio.TaskGroup() as workers:
            replays.append(await start_download(workers, store, request))

    @app.post("/api/v1/datasets/download/url", dependencies=[Depends(idempotency)])
    async def enqueue(tasks: BackgroundTasks) -> DownloadJobResponse:
        """Start the controlled job through Starlette's normal response lifecycle."""
        tasks.add_task(download)
        return DownloadJobResponse(
            job_id="job-1",
            status=DownloadJobStatus.QUEUED,
            message="queued",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/datasets/download/url", json={"url": url}, headers=_KEY
        )
    (replay,) = replays
    assert replay.replayed
    assert replay.job_id == "job-1"
    assert response.status_code == 200
    assert response.json()["job_id"] == replay.job_id


@pytest.mark.parametrize("final", [False, True], ids=["partial-body", "failed-final-send"])
async def test_interrupted_receipt_releases_key(final: bool) -> None:
    """Never cache an incomplete receipt, even when sending its final chunk failed."""
    store = IdempotencyStore()
    slot = ("POST", "/interrupted", "key")
    reservation = store.begin(slot, "body")
    assert isinstance(reservation, Reservation)

    async def raw(scope: Scope, receive: Receive, send: Send) -> None:
        """Emit a partial or final success frame before the disconnect."""
        scope["state"] = {"idempotency": reservation}
        await send({"type": "http.response.start", "status": 200})
        await send({"type": "http.response.body", "body": b"part", "more_body": not final})
        raise ConnectionError("incomplete body")

    async def receive() -> Message:
        """Reject unexpected body reads."""
        raise AssertionError("unexpected read")

    async def send(message: Message) -> None:
        """Fail at the last write before accepting the frame."""
        if final and message["type"] == "http.response.body":
            raise ConnectionError("failed send")

    with pytest.raises(ConnectionError, match="failed send" if final else "incomplete body"):
        await IdempotencyMiddleware(raw)({"type": "http"}, receive, send)
    assert isinstance(store.begin(slot, "body"), Reservation)


@pytest.mark.parametrize("key", [None, "retry-1"], ids=["unkeyed", "keyed"])
@pytest.mark.parametrize(
    ("route", "body"),
    [
        pytest.param(
            "/training/start", {"dataset_path": "mine", "project_name": "trial"}, id="training"
        ),
        pytest.param("/datasets/download/url", {"url": "https://example.test/data.zip"}, id="url"),
        pytest.param("/datasets/download/kaggle", {"dataset": "owner/data"}, id="kaggle"),
    ],
)
async def test_failed_send_does_not_publish_job(
    monkeypatch: pytest.MonkeyPatch, route: str, body: dict[str, str], key: str | None
) -> None:
    """A lost HTTP receipt leaves only the retry visible and runnable."""
    app = FastAPI()
    store = IdempotencyStore()
    install(app, store)
    app.include_router(training.router, prefix="/api/v1")
    app.include_router(datasets.router, prefix="/api/v1")
    runner = AsyncMock()
    monkeypatch.setattr(training, "training_jobs", JobStore())
    monkeypatch.setattr(datasets, "download_jobs", JobStore())
    monkeypatch.setattr(training, "run_training_job", runner)
    monkeypatch.setattr(datasets, "_run_url_download", runner)
    monkeypatch.setattr(datasets, "_run_kaggle_download", runner)
    monkeypatch.setattr(training, "_confined_dataset_path", Mock(return_value=Path("/mine")))
    monkeypatch.setattr(Path, "exists", lambda self: True)
    monkeypatch.setattr(datasets, "_datasets_dir", Mock(return_value=Path("/datasets")))
    monkeypatch.setattr(datasets, "_safe_dataset_path", Mock())
    monkeypatch.setattr(
        datasets,
        "fetch_kaggle_credentials",
        AsyncMock(return_value=KaggleCredentials(username="user", key="key")),
    )

    async def disconnect(scope: Scope, receive: Receive, send: Send) -> None:
        """Drop the receipt only after the real route produced a success response."""

        async def interrupted(message: Message) -> None:
            """Accept headers and reject the body."""
            if message["type"] == "http.response.body":
                raise ConnectionError("client disconnected")
            assert message["status"] == 200
            await send(message)

        await app(scope, receive, interrupted)

    headers = {IDEMPOTENCY_KEY_HEADER: key} if key else {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=disconnect), base_url="http://test"
    ) as client:
        with pytest.raises(ConnectionError, match="client disconnected"):
            await client.post("/api/v1" + route, json=body, headers=headers)
    runner.assert_not_awaited()
    assert len(training.training_jobs) == len(datasets.download_jobs) == 0

    async with asyncio.TaskGroup() as workers:
        if "url" in body:
            download = rpc.StartDownloadRequest(url=body["url"], idempotency_key=key)
            job_id = (await start_download(workers, store, download)).job_id
            job = datasets.download_jobs.get(job_id)
        elif "project_name" in body:
            request = rpc.StartTrainingRequest(
                dataset_path=body["dataset_path"],
                project_name=body["project_name"],
                idempotency_key=key,
            )
            job_id = (await start_training(workers, store, request)).job_id
            job = training.training_jobs.get(job_id)
        else:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post("/api/v1" + route, json=body, headers=headers)
            job_id = response.json()["job_id"]
            job = datasets.download_jobs.get(job_id)
        assert job is not None
        assert job.job_id == job_id
        assert job.status.value == "queued"
    runner.assert_awaited_once()
    assert len(training.training_jobs) + len(datasets.download_jobs) == 1


@pytest.mark.parametrize(
    "foreign",
    [
        pytest.param("other-middleware", id="unrelated-text"),
        pytest.param(False, id="false-flag"),
    ],
)
async def test_foreign_request_state_is_not_a_reservation(foreign: str | bool) -> None:
    """Forward the response unchanged without treating unrelated state as a receipt."""
    start: Message = {"type": "http.response.start", "status": 202}
    body: Message = {"type": "http.response.body", "body": b"queued"}

    async def raw(scope: Scope, receive: Receive, send: Send) -> None:
        """Simulate another middleware using the same request state key."""
        scope["state"] = {"idempotency": foreign}
        await send(start)
        await send(body)

    sent = AsyncMock()
    receive = AsyncMock()
    scope: Scope = {"type": "http"}
    await IdempotencyMiddleware(raw)(scope, receive, sent)
    assert [entry.args for entry in sent.await_args_list] == [(start,), (body,)]
    assert scope["state"]["idempotency"] is foreign
    receive.assert_not_awaited()
