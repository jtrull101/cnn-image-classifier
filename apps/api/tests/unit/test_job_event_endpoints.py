"""The job event endpoints stream typed status events and end with a terminal one.

The app is driven through its ASGI interface so each event is read the moment it is sent.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Iterator, MutableMapping
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from img_classifier_config import DatasetConfig
from oidc_tokens import USER_ROLE, Signer

from img_classifier_api.app import app
from img_classifier_api.job_events import JobEventHub
from img_classifier_api.routers import datasets as datasets_module
from img_classifier_api.routers import training as training_module
from img_classifier_api.routers.datasets import DownloadJobStatus
from img_classifier_api.routers.training import JobStatus, TrainingJobRequest

pytestmark = pytest.mark.unit

_SIGNER = Signer.generate()
_FORBIDDEN = 403
_OK = 200
_OK, _UNAUTHORIZED, _NOT_FOUND = 200, 401, 404
_TOTAL_EPOCHS = 4
_EVENT_END = b"\n\n"
_TRAINING_EVENTS = "/api/v1/training/jobs/{}/events"
_DOWNLOAD_EVENTS = "/api/v1/datasets/download/{}/events"

Message = MutableMapping[str, Any]


class _Stream:
    """One open GET request to the app, read event by event."""

    def __init__(self, path: str, headers: dict[str, str]) -> None:
        self.status = 0
        self.content_type = ""
        self._messages: asyncio.Queue[Message] = asyncio.Queue()
        self._disconnect = asyncio.Event()
        self._buffer = b""
        self._finished = False
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"host", b"test"),
                *((k.lower().encode(), v.encode()) for k, v in headers.items()),
            ],
            "client": ("testclient", 1),
            "server": ("test", 80),
        }
        self._task = asyncio.create_task(app(scope, self._receive, self._messages.put))

    async def _receive(self) -> Message:
        """Report a client disconnect once the test closes the stream."""
        await self._disconnect.wait()
        return {"type": "http.disconnect"}

    async def start(self) -> None:
        """Wait for the response headers."""
        message = await self._messages.get()
        self.status = message["status"]
        self.content_type = dict(message["headers"]).get(b"content-type", b"").decode()

    async def next_event(self) -> dict[str, Any] | None:
        """The next event's JSON data, or None once the response has ended."""
        while _EVENT_END not in self._buffer:
            if self._finished:
                return None
            message = await self._messages.get()
            self._buffer += message.get("body", b"")
            self._finished = not message.get("more_body", False)
        raw, self._buffer = self._buffer.split(_EVENT_END, 1)
        lines = [line for line in raw.decode().split("\n") if line.startswith("data:")]
        return json.loads(lines[0].removeprefix("data:").strip()) if lines else {}

    async def body(self) -> bytes:
        """Everything the response sent, for non-streaming answers such as errors."""
        while not self._finished:
            message = await self._messages.get()
            self._buffer += message.get("body", b"")
            self._finished = not message.get("more_body", False)
        return self._buffer

    async def events(self) -> list[dict[str, Any]]:
        """Every remaining event until the response ends."""
        found = []
        while (event := await self.next_event()) is not None:
            found.append(event)
        return found

    async def close(self) -> None:
        """Disconnect and wait for the app to finish."""
        self._disconnect.set()
        await self._task


@asynccontextmanager
async def _open(path: str, token: str | None = None) -> AsyncIterator[_Stream]:
    """Open a stream, with a bearer token if given, and close it afterwards."""
    stream = _Stream(path, {} if token is None else {"Authorization": f"Bearer {token}"})
    await stream.start()
    try:
        yield stream
    finally:
        await stream.close()


@pytest.fixture(autouse=True)
def _clean_state() -> Iterator[None]:
    """Start every test with no jobs."""
    training_module.training_jobs.clear()
    datasets_module.download_jobs.clear()
    yield
    training_module.training_jobs.clear()
    datasets_module.download_jobs.clear()


def _training_job(job_id: str, status: JobStatus = JobStatus.QUEUED) -> None:
    """Register a training job the way POST /training/start does."""
    training_module.training_jobs.add(
        job_id,
        training_module.TrainingStatusResponse.model_validate(
            {
                "job_id": job_id,
                "status": status,
                "progress": 0.0,
                "current_epoch": None,
                "total_epochs": _TOTAL_EPOCHS,
                "current_metrics": None,
                "final_results": None,
                "error": None,
                "created_at": datetime(2026, 1, 1),
                "started_at": None,
                "completed_at": None,
            }
        ),
    )


def _download_job(job_id: str, status: DownloadJobStatus = DownloadJobStatus.QUEUED) -> None:
    """Register a dataset download job the way the download endpoints do."""
    datasets_module.download_jobs.add(
        job_id,
        datasets_module.DownloadStatusResponse.model_validate(
            {
                "job_id": job_id,
                "status": status,
                "message": "queued",
                "dataset_name": None,
                "dataset_path": None,
                "error": None,
                "created_at": datetime(2026, 1, 1),
                "completed_at": None,
            }
        ),
    )


_ENDPOINTS = pytest.mark.parametrize(
    ("template", "register", "publish", "running", "done"),
    [
        pytest.param(
            _TRAINING_EVENTS,
            _training_job,
            lambda job_id: training_module.publish_training_status(job_id),
            JobStatus.RUNNING,
            JobStatus.COMPLETED,
            id="training",
        ),
        pytest.param(
            _DOWNLOAD_EVENTS,
            _download_job,
            lambda job_id: datasets_module.publish_download_status(job_id),
            DownloadJobStatus.RUNNING,
            DownloadJobStatus.COMPLETED,
            id="dataset-download",
        ),
    ],
)


@_ENDPOINTS
async def test_unknown_job_is_404_before_any_stream_starts(
    template: str, register: Callable, publish: Callable, running: str, done: str
) -> None:
    """An unknown job answers with a normal JSON 404, not an empty event stream."""
    async with _open(template.format("missing")) as stream:
        body = await stream.body()

    assert (stream.status, "missing" in json.loads(body)["detail"]) == (_NOT_FOUND, True)


@_ENDPOINTS
@pytest.mark.parametrize(
    ("roles", "status"),
    [(None, _UNAUTHORIZED), ((), _FORBIDDEN), ((USER_ROLE,), _OK)],
    ids=["no-token->401", "no-role->403", "user-token->200"],
)
async def test_events_need_a_users_token(
    monkeypatch: pytest.MonkeyPatch,
    template: str,
    register: Callable,
    publish: Callable,
    running: str,
    done: str,
    roles: tuple[str, ...] | None,
    status: int,
) -> None:
    """The streams check the token like every other /api route."""
    _SIGNER.trust(monkeypatch)
    register("job")

    async with _open(template.format("job"), None if roles is None else _SIGNER.token(*roles)) as (
        stream
    ):
        assert stream.status == status


@_ENDPOINTS
async def test_stream_sends_current_state_then_each_update_then_ends(
    template: str, register: Callable, publish: Callable, running: str, done: str
) -> None:
    """A client sees the state it joined at, every change after it, and the end."""
    register("job")
    jobs = (
        training_module.training_jobs if "training" in template else datasets_module.download_jobs
    )

    async with _open(template.format("job")) as stream:
        assert (stream.status, stream.content_type.split(";")[0]) == (_OK, "text/event-stream")
        first = await stream.next_event()
        jobs.update("job", status=running)
        publish("job")
        second = await stream.next_event()
        jobs.update("job", status=done)
        publish("job")
        third = await stream.next_event()
        after_end = await stream.next_event()

    assert (first["status"], second["status"], third["status"], after_end) == (
        "queued",
        str(running),
        str(done),
        None,
    )


@_ENDPOINTS
async def test_a_finished_job_sends_its_outcome_and_closes(
    template: str, register: Callable, publish: Callable, running: str, done: str
) -> None:
    """Joining after the end still gives the result, and does not hang."""
    register("job")
    jobs = (
        training_module.training_jobs if "training" in template else datasets_module.download_jobs
    )
    jobs.update("job", status=done)

    async with _open(template.format("job")) as stream:
        events = await stream.events()

    assert [event["status"] for event in events] == [str(done)]


async def test_training_event_has_the_status_response_shape() -> None:
    """The payload is the same typed model the status endpoint returns."""
    _training_job("job", JobStatus.COMPLETED)

    async with _open(_TRAINING_EVENTS.format("job")) as stream:
        event = (await stream.events())[0]

    assert sorted(event) == sorted(training_module.TrainingStatusResponse.model_fields)


async def test_deleting_a_training_job_sends_a_cancelled_event_and_closes_streams() -> None:
    """Cancelling is a terminal event for anyone watching the job."""
    _training_job("job", JobStatus.RUNNING)

    async with _open(_TRAINING_EVENTS.format("job")) as stream:
        assert (await stream.next_event())["status"] == "running"
        await training_module.cancel_training_job("job")
        cancelled = await stream.next_event()
        after = await stream.next_event()

    assert (cancelled["status"], after) == ("cancelled", None)


async def test_epochs_update_progress_and_current_metrics() -> None:
    """Each finished epoch publishes progress and the scores Keras reported."""
    _training_job("job", JobStatus.RUNNING)

    async with _open(_TRAINING_EVENTS.format("job")) as stream:
        await stream.next_event()
        training_module.record_epoch("job", 1, {"loss": 0.5, "accuracy": 0.75, "val_loss": 0.6})
        event = await stream.next_event()

    assert (event["current_epoch"], event["progress"], event["current_metrics"]) == (
        2,
        50.0,
        {"epoch": 2, "loss": 0.5, "accuracy": 0.75, "val_loss": 0.6, "val_accuracy": None},
    )


def _to_thread_giving(outcome: Any) -> Any:
    """Patch asyncio.to_thread so the orchestrator run returns, or raises, ``outcome``."""
    if isinstance(outcome, Exception):
        return patch("asyncio.to_thread", AsyncMock(side_effect=outcome))
    return patch("asyncio.to_thread", AsyncMock(return_value=outcome))


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        pytest.param(
            {"metrics": {"accuracy": 0.9, "loss": 0.1}, "model_path": None},
            ["running", "completed"],
            id="success",
        ),
        pytest.param(RuntimeError("boom"), ["running", "failed"], id="failure"),
    ],
)
async def test_running_a_job_publishes_its_transitions(
    tmp_path: Any, outcome: Any, expected: list[str]
) -> None:
    """run_training_job emits running, then completed or failed."""
    _training_job("job")
    request = TrainingJobRequest(dataset_path=str(tmp_path), project_name="p")

    with (
        training_module.training_events.subscribe("job") as queue,
        patch("img_classifier_api.routers.training.DatasetDetector") as detector,
        patch("img_classifier_api.routers.training.TrainingOrchestrator"),
        _to_thread_giving(outcome),
    ):
        detector.return_value.create_config.return_value = MagicMock(spec=DatasetConfig)
        await training_module.run_training_job("job", request)
        seen = []
        while not queue.empty():
            seen.append(str(queue.get_nowait().status))

    assert seen == expected


def test_each_router_has_its_own_hub() -> None:
    """Training and dataset events never share subscribers."""
    assert (
        isinstance(training_module.training_events, JobEventHub),
        training_module.training_events is datasets_module.download_events,
    ) == (True, False)
