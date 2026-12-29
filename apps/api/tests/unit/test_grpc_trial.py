"""Bound the opt-in transport and reject ambiguous bearer credentials."""

import asyncio
import hashlib
import io
import json
import logging
import uuid
from collections.abc import AsyncGenerator, Iterator
from contextlib import aclosing, nullcontext
from datetime import UTC, datetime
from itertools import repeat
from pathlib import Path
from unittest.mock import ANY, AsyncMock, MagicMock, Mock, call

import grpc
import pytest
from classifier.v1 import classifier_pb2 as rpc
from classifier.v1.classifier_pb2 import (
    GetHealthRequest,
    GetHealthResponse,
    PredictRequest,
    PredictResponse,
    WatchDownloadRequest,
)
from fastapi import FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from google.protobuf.json_format import ParseDict
from grpc import StatusCode, aio
from httpx import ASGITransport, AsyncClient
from img_classifier_config import ArchitectureComplexity
from oidc_tokens import CREATOR_ROLE, USER_ROLE, Signer
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import Histogram, InMemoryMetricReader, Sum
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, get_current_span
from opentelemetry.trace import StatusCode as SpanStatus

from img_classifier_api import dataset_inventory, grpc_trial
from img_classifier_api.comparison import EncodedImage, compare_models
from img_classifier_api.compute_device import DeviceKind
from img_classifier_api.grpc_trial import ClassifierService, bearer_token, grpc_address
from img_classifier_api.idempotency import IdempotencyStore, StoredResponse
from img_classifier_api.job_store import JobStore
from img_classifier_api.logging_setup import JsonFormatter
from img_classifier_api.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, encode_cursor
from img_classifier_api.routers import datasets, training
from img_classifier_api.routers.datasets import (
    DownloadJobStatus,
    DownloadStatusResponse,
    download_events,
    download_jobs,
    publish_download_status,
)
from img_classifier_api.schemas import HealthCheckResponse, MessageResponse, PredictionResponse
from img_classifier_api.telemetry import Telemetry

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        pytest.param((), None, id="missing"),
        pytest.param((("authorization", "Bearer "),), None, id="empty"),
        pytest.param((("authorization", "Basic demo"),), None, id="wrong-scheme"),
        pytest.param((("authorization", "Bearer  token"),), None, id="double-space"),
        pytest.param((("authorization", "Bearer token\n"),), None, id="trailing-newline"),
        pytest.param((("authorization", "Bearer token\tmore"),), None, id="tab"),
        pytest.param((("authorization", "Bearer ok"),), "ok", id="canonical"),
        pytest.param((("authorization", "Bearer x y"),), None, id="multiple-words"),
        pytest.param((("authorization", b"x"),), None, id="binary"),
        pytest.param(
            (("authorization", "Bearer x"), ("authorization", "Bearer y")), None, id="duplicate"
        ),
        pytest.param((("other", "x"), ("authorization", "bearer valid")), "valid", id="bearer"),
    ],
)
def test_bearer_token(metadata: tuple[tuple[str, str | bytes], ...], expected: str | None) -> None:
    """One bearer value is required independently of the transport identity."""
    assert bearer_token(metadata) == expected


def test_default_is_off() -> None:
    """An HTTP-only installation must not bind a second port."""
    assert grpc_address({}) is None


def test_trial_rejects_disabled_authorization() -> None:
    """A development HTTP opt-out may never disable the gRPC identity check."""
    with pytest.raises(ValueError, match="^gRPC requires OIDC authentication$"):
        grpc_address(
            {"IMG_CLASSIFIER_GRPC_ADDRESS": "localhost:0", "IMG_CLASSIFIER_AUTH_DISABLED": "true"}
        )


def _assert_download_metrics(reader: InMemoryMetricReader, status: str | None) -> None:
    """Count only the stream, independently of concurrent unary status reads."""
    data = reader.get_metrics_data()
    assert data is not None
    metrics = {
        metric.name: metric.data
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
    }
    active = metrics["classifier.grpc.active"]
    assert isinstance(active, Sum)
    (stream,) = [
        point
        for point in active.data_points
        if point.attributes and point.attributes["rpc.method"] == "WatchDownload"
    ]
    assert stream.value == int(status is None)
    if status is None:
        assert "rpc.server.call.duration" not in metrics
        return
    duration = metrics["rpc.server.call.duration"]
    assert isinstance(duration, Histogram)
    (sample,) = [
        point
        for point in duration.data_points
        if point.attributes and point.attributes["rpc.method"] == "WatchDownload"
    ]
    assert sample.count == 1
    assert sample.attributes is not None
    assert sample.attributes["rpc.status"] == status


@pytest.mark.parametrize(
    "terminal",
    [DownloadJobStatus.COMPLETED, DownloadJobStatus.FAILED, None],
    ids=["completed", "failed", "cancel"],
)
async def test_download_stream_releases_subscription(
    monkeypatch: pytest.MonkeyPatch, terminal: DownloadJobStatus | None
) -> None:
    """A snapshot precedes updates, and both terminal and cancelled streams release the queue."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = Mock(spec=aio.ServicerContext)
    trace_id = "1234567890abcdef1234567890abcdef"
    parent_id = "1122334455667788"
    context.invocation_metadata.return_value = (
        ("authorization", f"Bearer {signer.token(USER_ROLE)}"),
        ("traceparent", f"00-{trace_id}-{parent_id}-01"),
    )
    context.time_remaining.return_value = 10
    reader = InMemoryMetricReader()
    spans = InMemorySpanExporter()
    tracer = TracerProvider()
    tracer.add_span_processor(SimpleSpanProcessor(spans))
    telemetry = Telemetry(tracer, MeterProvider(metric_readers=(reader,)))
    service = ClassifierService(FastAPI(), AsyncMock(), telemetry)
    job_id = uuid.uuid4().hex
    created = datetime(2026, 1, 1, tzinfo=UTC)
    job = DownloadStatusResponse(
        job_id=job_id,
        status=DownloadJobStatus.RUNNING,
        message="receiving",
        dataset_name="sample",
        dataset_path="datasets/sample",
        error=None,
        created_at=created,
        completed_at=None,
    )
    download_jobs.add(job_id, job)
    try:
        request = WatchDownloadRequest(job_id=job_id)
        watch = service.WatchDownload(request, context)
        assert isinstance(watch, AsyncGenerator)
        async with asyncio.timeout(5), aclosing(watch) as events:
            first = await anext(events)
            _assert_download_metrics(reader, None)
            assert not spans.get_finished_spans()
            assert first.job_id == job_id
            assert first.status == "running"
            assert first.message == "receiving"
            assert first.dataset_name == "sample"
            assert first.dataset_path == "datasets/sample"
            read = await service.GetDownloadStatus(
                rpc.GetDownloadStatusRequest(job_id=job_id), context
            )
            assert read.snapshot == first
            assert first.created_at == created.isoformat()
            assert not first.HasField("completed_at")
            assert download_events.subscriber_count(job_id) == 1
            if terminal:
                download_jobs.update(
                    job_id,
                    status=terminal,
                    completed_at=created,
                    error="download failed" if terminal == DownloadJobStatus.FAILED else None,
                )
                publish_download_status(job_id)
                final = await anext(events)
                assert final.status == terminal.value
                if terminal == DownloadJobStatus.FAILED:
                    assert final.error == "download failed"
                else:
                    assert not final.HasField("error")
                assert final.completed_at == created.isoformat()
                with pytest.raises(StopAsyncIteration):
                    await anext(events)
            else:
                # Keep the span in the task that opened it while cancelling the blocked read.
                task = asyncio.current_task()
                assert task is not None
                asyncio.get_running_loop().call_soon(task.cancel)
                with pytest.raises(asyncio.CancelledError):
                    await anext(events)
                task.uncancel()
                assert download_events.subscriber_count(job_id) == 0
            expected = StatusCode.CANCELLED if terminal is None else StatusCode.OK
            _assert_download_metrics(reader, expected.name)
            (span,) = [
                item for item in spans.get_finished_spans() if item.name.endswith("/WatchDownload")
            ]
            assert span.parent is not None
            assert span.parent.trace_id == int(trace_id, 16)
            assert span.parent.span_id == int(parent_id, 16)
            assert span.attributes is not None
            assert span.attributes["rpc.grpc.status_code"] == expected.value[0]
    finally:
        telemetry.shutdown()
        download_jobs.remove(job_id)
    assert download_events.subscriber_count(job_id) == 0


def _context(token: str, trace_id: str = "1234567890abcdef1234567890abcdef") -> Mock:
    """Build a call with a real trace parent and a bounded deadline."""
    context = Mock(spec=aio.ServicerContext)
    context.invocation_metadata.return_value = (
        ("authorization", f"Bearer {token}"),
        ("traceparent", f"00-{trace_id}-1122334455667788-01"),
        ("foo-bin", b"bytes"),
    )
    context.time_remaining.return_value = 10
    context.abort.side_effect = aio.AbortError()
    return context


@pytest.mark.parametrize(
    ("failure", "status", "detail"),
    [
        pytest.param("deadline", StatusCode.INVALID_ARGUMENT, "Deadline required", id="unbounded"),
        pytest.param("missing", StatusCode.UNAUTHENTICATED, "Bearer token required", id="no-token"),
        pytest.param(
            "signature", StatusCode.UNAUTHENTICATED, "Invalid credentials", id="bad-token"
        ),
        pytest.param("role", StatusCode.PERMISSION_DENIED, "Insufficient role", id="no-role"),
        pytest.param("missing-job", StatusCode.NOT_FOUND, "Download not found", id="missing-job"),
    ],
)
async def test_rejected_calls(
    monkeypatch: pytest.MonkeyPatch, failure: str, status: StatusCode, detail: str
) -> None:
    """Reject invalid metadata before reading state, reporting only a fixed reason."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    token = signer.token() if failure == "role" else signer.token(USER_ROLE)
    context = _context("invalid" if failure == "signature" else token)
    context.code.return_value = status
    if failure == "deadline":
        context.time_remaining.return_value = None
    if failure == "missing":
        context.invocation_metadata.return_value = None
    health = AsyncMock()
    reader = InMemoryMetricReader()
    spans = InMemorySpanExporter()
    tracer = TracerProvider()
    tracer.add_span_processor(SimpleSpanProcessor(spans))
    telemetry = Telemetry(tracer, MeterProvider(metric_readers=(reader,)))
    service = ClassifierService(FastAPI(), health, telemetry)
    try:
        with pytest.raises(aio.AbortError):
            if failure == "missing-job":
                await anext(service.WatchDownload(WatchDownloadRequest(job_id="absent"), context))
            else:
                await service.GetHealth(GetHealthRequest(), context)
        method = "WatchDownload" if failure == "missing-job" else "GetHealth"
        _assert_rejection_telemetry(reader, spans, method, status)
    finally:
        telemetry.shutdown()
    context.abort.assert_awaited_once_with(status, detail)
    health.assert_not_awaited()


def _assert_rejection_telemetry(
    reader: InMemoryMetricReader, spans: InMemorySpanExporter, method: str, status: StatusCode
) -> None:
    """Allow only public RPC labels and require balanced accounting on rejection."""
    name = "classifier.v1.ClassifierService"
    labels = {"rpc.system": "grpc", "rpc.method": method, "rpc.service": name}
    (span,) = spans.get_finished_spans()
    assert span.name == f"{name}/{method}"
    assert span.kind == SpanKind.SERVER
    assert span.status.status_code == SpanStatus.ERROR
    assert span.status.description is None
    assert not span.events
    assert span.attributes == {**labels, "rpc.grpc.status_code": status.value[0]}
    data = reader.get_metrics_data()
    assert data is not None
    metrics = {
        metric.name: metric.data
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
    }
    active = metrics["classifier.grpc.active"]
    assert isinstance(active, Sum)
    (current,) = active.data_points
    assert current.attributes == labels
    assert current.value == 0
    duration = metrics["rpc.server.call.duration"]
    assert isinstance(duration, Histogram)
    (sample,) = duration.data_points
    assert sample.attributes == {**labels, "rpc.status": status.name}
    assert sample.count == 1
    assert sample.sum >= 0


async def test_health_trace_and_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retain every snapshot field and propagate the parent without recording credentials."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    token = signer.token(USER_ROLE)
    context = _context(token)
    authorize = Mock(wraps=grpc_trial.require_user)
    monkeypatch.setattr(grpc_trial, "require_user", authorize)
    snapshot = HealthCheckResponse(
        status="healthy",
        models_loaded=2,
        current_model="example",
        websocket_connections=3,
        compute_device=DeviceKind.GPU,
        gpu_count=1,
    )
    tracer, meter = MagicMock(), Mock()
    meter.get_meter.return_value.create_up_down_counter.return_value = active = Mock()
    meter.get_meter.return_value.create_histogram.return_value = duration = Mock()
    service = ClassifierService(
        FastAPI(), AsyncMock(return_value=snapshot), Telemetry(tracer, meter)
    )
    response = await service.GetHealth(GetHealthRequest(), context)
    authorize.assert_called_once_with(
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    )
    assert response == GetHealthResponse(
        status="healthy",
        models_loaded=2,
        current_model="example",
        websocket_connections=3,
        compute_device="gpu",
        gpu_count=1,
    )
    name = "classifier.v1.ClassifierService"
    tracer.get_tracer.assert_called_once_with(name)
    meter.get_meter.assert_called_once_with(name)
    metrics = meter.get_meter.return_value
    metrics.create_up_down_counter.assert_called_once_with("classifier.grpc.active")
    metrics.create_histogram.assert_called_once_with("rpc.server.call.duration", unit="s")
    labels = {"rpc.system": "grpc", "rpc.method": "GetHealth", "rpc.service": name}
    span = tracer.get_tracer.return_value.start_as_current_span
    span.assert_called_once_with(
        f"{name}/GetHealth",
        context=ANY,
        kind=SpanKind.SERVER,
        attributes=labels,
        record_exception=False,
        set_status_on_exception=False,
    )
    parent = get_current_span(span.call_args.kwargs["context"]).get_span_context()
    assert parent.trace_id == 0x1234567890ABCDEF1234567890ABCDEF
    assert active.add.call_args_list == [call(1, labels), call(-1, labels)]
    duration.record.assert_called_once_with(ANY, {**labels, "rpc.status": "OK"})
    assert duration.record.call_args.args[0] >= 0
    recorded = span.return_value.__enter__.return_value
    recorded.set_attribute.assert_called_once_with("rpc.grpc.status_code", 0)
    recorded.set_status.assert_not_called()


@pytest.mark.parametrize("model", [None, "selected"], ids=["default", "explicit"])
async def test_prediction_shares_application_state(
    monkeypatch: pytest.MonkeyPatch, model: str | None
) -> None:
    """Preserve optional model selection and return all class probabilities."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    result = PredictionResponse(
        class_name="b", confidence=0.75, probabilities={"a": 0.25, "b": 0.75}, model_name="example"
    )
    predict = AsyncMock(return_value=(result, b"image", None))
    monkeypatch.setattr(grpc_trial, "predict_bytes", predict)
    request = PredictRequest(image=b"image", model_name=model)
    response = await service.Predict(request, _context(signer.token(USER_ROLE)))
    predict.assert_awaited_once_with(app, b"image", model)
    assert response == PredictResponse(
        class_name="b", confidence=0.75, probabilities={"a": 0.25, "b": 0.75}, model_name="example"
    )


@pytest.mark.parametrize("address", ["", "  "], ids=["empty", "blank"])
async def test_inactive_listener(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    """Do not start or bind a server during ordinary HTTP startup."""
    monkeypatch.setenv("IMG_CLASSIFIER_GRPC_ADDRESS", address)
    create = Mock()
    monkeypatch.setattr(aio, "server", create)
    async with grpc_trial.grpc_listener(FastAPI(), AsyncMock(), Telemetry(Mock(), Mock())) as port:
        assert port is None
    create.assert_not_called()


async def test_listener_requires_tls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing credentials fail startup before allocating a server socket."""
    Signer.generate().trust(monkeypatch)
    monkeypatch.setenv("IMG_CLASSIFIER_GRPC_ADDRESS", "localhost:0")
    monkeypatch.delenv("IMG_CLASSIFIER_GRPC_TLS_DIR", raising=False)
    with pytest.raises(ValueError, match="^IMG_CLASSIFIER_GRPC_TLS_DIR is required for gRPC$"):
        async with grpc_trial.grpc_listener(FastAPI(), AsyncMock(), Telemetry(Mock(), Mock())):
            pytest.fail("Listener started without mTLS")


@pytest.mark.parametrize(
    "startup_error",
    [
        pytest.param(None, id="running-lifespan-interrupted"),
        pytest.param(RuntimeError, id="startup-failed"),
        pytest.param(asyncio.CancelledError, id="startup-cancelled"),
    ],
)
async def test_listener_configuration_and_drain(
    monkeypatch: pytest.MonkeyPatch, startup_error: type[BaseException] | None
) -> None:
    """Apply the message limit, certificate roles and secure shutdown on exceptional exit."""
    Signer.generate().trust(monkeypatch)
    monkeypatch.setenv("IMG_CLASSIFIER_GRPC_ADDRESS", " localhost:0 ")
    monkeypatch.setenv("IMG_CLASSIFIER_MAX_UPLOAD_BYTES", "256")
    monkeypatch.setenv("IMG_CLASSIFIER_GRPC_TLS_DIR", " /tls ")
    monkeypatch.setattr(Path, "read_bytes", lambda path: str(path).encode())
    server = Mock(spec=aio.Server)
    server.add_secure_port.return_value = 50051
    create, credentials, register = Mock(return_value=server), Mock(), Mock()
    monkeypatch.setattr(aio, "server", create)
    monkeypatch.setattr(grpc, "ssl_server_credentials", credentials)
    monkeypatch.setattr(grpc_trial.services, "add_ClassifierServiceServicer_to_server", register)
    app, health, telemetry = FastAPI(), AsyncMock(), Telemetry(Mock(), Mock())
    if startup_error is not None:
        server.start.side_effect = startup_error("lifespan interrupted")
    with pytest.raises(startup_error or RuntimeError, match="lifespan interrupted"):
        async with grpc_trial.grpc_listener(app, health, telemetry) as port:
            assert startup_error is None
            assert port == 50051
            raise RuntimeError("lifespan interrupted")
    server.start.assert_awaited_once_with()
    server.stop.assert_awaited_once_with(5)
    create.assert_called_once_with(
        options=(("grpc.max_receive_message_length", 8448), ("grpc.so_reuseport", 0))
    )
    credentials.assert_called_once_with(
        [(b"/tls/server.key", b"/tls/server.crt")],
        root_certificates=b"/tls/client-ca.crt",
        require_client_auth=True,
    )
    server.add_secure_port.assert_called_once_with("localhost:0", credentials.return_value)
    register.assert_called_once_with(ANY, server)
    service = register.call_args.args[0]
    assert service.app is app and service.health is health


async def test_concurrent_worker_trace_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the originating RPC trace on each worker even when two calls overlap."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    token = signer.token(USER_ROLE)
    parents = ("1" * 32, "2" * 32)
    barrier = asyncio.Barrier(len(parents))
    tracer = TracerProvider()

    async def invoke(parent: str) -> None:
        """Emit a worker log while both RPC spans are active."""

        async def health() -> HealthCheckResponse:
            """Collect the formatted record on a worker before returning the snapshot."""
            await barrier.wait()
            record = logging.makeLogRecord({"msg": "worker"})
            line = await asyncio.to_thread(JsonFormatter().format, record)
            assert json.loads(line)["trace_id"] == parent
            return HealthCheckResponse(
                status="healthy",
                models_loaded=0,
                current_model=None,
                websocket_connections=0,
                compute_device=DeviceKind.CPU,
                gpu_count=0,
            )

        service = ClassifierService(FastAPI(), health, Telemetry(tracer, Mock()))
        await service.GetHealth(GetHealthRequest(), _context(token, parent))
        assert not get_current_span().get_span_context().is_valid

    try:
        async with asyncio.TaskGroup() as group:
            for parent in parents:
                group.create_task(invoke(parent))
    finally:
        tracer.shutdown()


async def test_internal_error_hides_cause(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Keep sensitive details out of both the RPC status and the formatted server traceback."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(USER_ROLE))
    health = AsyncMock(side_effect=ValueError("sentinel-secret"))
    tracer = TracerProvider()
    service = ClassifierService(FastAPI(), health, Telemetry(tracer, Mock()))
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    grpc_trial.logger.addHandler(handler)
    try:
        with pytest.raises(aio.AbortError):
            await service.GetHealth(GetHealthRequest(), context)
    finally:
        grpc_trial.logger.removeHandler(handler)
        tracer.shutdown()
    assert json.loads(output.getvalue())["trace_id"] == "1234567890abcdef1234567890abcdef"
    assert not get_current_span().get_span_context().is_valid
    context.abort.assert_awaited_once_with(StatusCode.INTERNAL, "Classifier request failed")
    assert "gRPC GetHealth failed" in caplog.text
    assert "sentinel-secret" not in caplog.text


@pytest.mark.parametrize("terminal", ["completed", "failed", "cancelled", "disconnect", "queued"])
async def test_training_snapshots(monkeypatch: pytest.MonkeyPatch, terminal: str) -> None:
    """Preserve optional scores and release the event queue on every exit."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(USER_ROLE))
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    job_id = uuid.uuid4().hex
    created = datetime(2026, 1, 1, tzinfo=UTC)
    training.training_jobs.add(
        job_id,
        training.TrainingStatusResponse(
            job_id=job_id,
            status=training.JobStatus.RUNNING,
            progress=25.5,
            current_epoch=1,
            total_epochs=4,
            current_metrics=training.TrainingMetrics(
                epoch=1, loss=0, accuracy=0.5, val_loss=0.1, val_accuracy=0.9
            ),
            final_results=None,
            error=None,
            created_at=created,
            started_at=created,
            completed_at=None,
        ),
    )
    try:
        read = rpc.GetTrainingStatusRequest(job_id=job_id)
        if terminal == "queued":
            training.training_jobs.update(
                job_id,
                status=training.JobStatus.QUEUED,
                progress=0,
                current_epoch=None,
                started_at=None,
                current_metrics=None,
            )
            queued = (await service.GetTrainingStatus(read, context)).snapshot
            assert queued == rpc.TrainingSnapshot(
                job_id=job_id, status="queued", total_epochs=4, created_at=created.isoformat()
            )
            return
        watch = service.WatchTraining(rpc.WatchTrainingRequest(job_id=job_id), context)
        assert isinstance(watch, AsyncGenerator)
        async with asyncio.timeout(5), aclosing(watch):
            first = (await anext(watch)).snapshot
            assert first == (await service.GetTrainingStatus(read, context)).snapshot
            assert first == rpc.TrainingSnapshot(
                job_id=job_id,
                status="running",
                progress=25.5,
                current_epoch=1,
                total_epochs=4,
                current_metrics=rpc.TrainingMetrics(
                    epoch=1, loss=0, accuracy=0.5, val_loss=0.1, val_accuracy=0.9
                ),
                created_at=created.isoformat(),
                started_at=created.isoformat(),
            )
            assert training.training_events.subscriber_count(job_id) == 1
            if terminal == "disconnect":
                pending = asyncio.ensure_future(anext(watch))
                asyncio.get_running_loop().call_soon(pending.cancel)
                with pytest.raises(asyncio.CancelledError):
                    await pending
            else:
                result = (
                    training.TrainingResults(
                        accuracy=0.8,
                        loss=0.2,
                        train_accuracy=0.9,
                        train_loss=0.1,
                        val_accuracy=0.7,
                        val_loss=0.3,
                        test_accuracy=0.8,
                        test_loss=0,
                        model_path="model.keras",
                    )
                    if terminal == "completed"
                    else None
                )
                training.training_jobs.update(
                    job_id,
                    status=training.JobStatus(terminal),
                    completed_at=created,
                    final_results=result,
                    error="failed" if terminal == "failed" else None,
                )
                training.publish_training_status(job_id)
                final = (await anext(watch)).snapshot
                assert final.status == terminal
                assert final.completed_at == created.isoformat()
                assert final.HasField("error") == (terminal == "failed")
                assert final.HasField("final_results") == (terminal == "completed")
                if terminal == "failed":
                    assert final.error == "failed"
                if result:
                    assert final.final_results == rpc.TrainingResults(
                        accuracy=0.8,
                        loss=0.2,
                        train_accuracy=0.9,
                        train_loss=0.1,
                        val_accuracy=0.7,
                        val_loss=0.3,
                        test_accuracy=0.8,
                        test_loss=0,
                        model_path="model.keras",
                    )
                with pytest.raises(StopAsyncIteration):
                    await anext(watch)
            assert training.training_events.subscriber_count(job_id) == 0
    finally:
        training.training_jobs.remove(job_id)


@pytest.mark.parametrize("timestamp", ["invalid", "2026-01-01T00:00:00"], ids=["invalid", "naive"])
def test_training_cursor_requires_timezone(timestamp: str) -> None:
    """Reject a timestamp that cannot be compared to stored UTC job times."""
    with pytest.raises(HTTPException) as caught:
        training._position_after(encode_cursor(timestamp, "job"), 0)
    assert caught.value.status_code == 400


async def test_model_cursor_crosses_transports(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the same cursor for HTTP and RPC and retain zero-valued accuracy."""
    from img_classifier_api.schemas import ModelInfo

    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(USER_ROLE))
    app = FastAPI()
    app.state.model_manager = Mock(
        current_model_name="b",
        model_info={
            name: ModelInfo(
                name=name,
                path=f"/m/{name}",
                num_classes=2,
                class_names=["normal", "other"],
                input_shape=[32, 32, 1],
                accuracy=score,
            )
            for name, score in (("b", None), ("a", 0.0))
        },
    )
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    first = await service.ListModels(rpc.ListModelsRequest(limit=1), context)
    assert first == rpc.ListModelsResponse(
        models=[
            rpc.ModelInfo(
                name="a",
                path="/m/a",
                num_classes=2,
                class_names=["normal", "other"],
                input_shape=[32, 32, 1],
                accuracy=0.0,
            )
        ],
        total=2,
        current_model="b",
        next_cursor=encode_cursor("a"),
    )
    app.include_router(grpc_trial.models.router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        start = await client.get("/models", params={"limit": 1})
        http_first = ParseDict(start.raise_for_status().json(), rpc.ListModelsResponse())
        assert http_first == first
        last = await service.ListModels(
            rpc.ListModelsRequest(cursor=http_first.next_cursor), context
        )
        end = await client.get("/models", params={"cursor": first.next_cursor})
        assert end.raise_for_status().json()["next_cursor"] is None
        assert ParseDict(end.json(), rpc.ListModelsResponse()) == last
    assert [model.name for model in last.models] == ["b"]
    assert not last.models[0].HasField("accuracy")
    assert not last.HasField("next_cursor")


@pytest.mark.parametrize("limit", [0, MAX_PAGE_SIZE + 1], ids=["zero", "above-maximum"])
async def test_invalid_list_limit(monkeypatch: pytest.MonkeyPatch, limit: int) -> None:
    """Reject unbounded reads before attempting to list the filesystem."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(USER_ROLE))
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    inventory = AsyncMock()
    monkeypatch.setattr(grpc_trial, "list_datasets", inventory)
    with pytest.raises(aio.AbortError):
        await service.ListDatasets(rpc.ListDatasetsRequest(limit=limit), context)
    inventory.assert_not_awaited()
    context.abort.assert_awaited_once_with(
        StatusCode.INVALID_ARGUMENT, "Invalid page limit or cursor"
    )


@pytest.mark.parametrize(
    "cursor",
    ["", "private-id", encode_cursor("2026-01-01", "job")],
    ids=["empty", "malformed", "timezone-missing"],
)
async def test_invalid_training_page(monkeypatch: pytest.MonkeyPatch, cursor: str) -> None:
    """An explicitly invalid cursor must never restart pagination or expose its value."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(USER_ROLE))
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    with pytest.raises(aio.AbortError):
        await service.ListTrainingJobs(rpc.ListTrainingJobsRequest(cursor=cursor), context)
    context.abort.assert_awaited_once_with(
        StatusCode.INVALID_ARGUMENT, "Invalid page limit or cursor"
    )


@pytest.mark.parametrize("limit", [None, MAX_PAGE_SIZE], ids=["http-default", "maximum"])
async def test_dataset_page_capacity(monkeypatch: pytest.MonkeyPatch, limit: int | None) -> None:
    """Keep paths and full counts across a page boundary with a large inventory."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(USER_ROLE))
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    root = Path("/datasets")
    count = MAX_PAGE_SIZE + 1
    inventory = [root / f"d{i:04}" for i in reversed(range(count))]

    def children(path: Path) -> Iterator[Path]:
        """Represent each dataset with the item count encoded in its name."""
        return repeat(path, int(path.name[1:]))

    monkeypatch.setattr(datasets, "_datasets_dir", Mock(return_value=root))
    monkeypatch.setattr(Path, "exists", lambda path: path == root)
    monkeypatch.setattr(Path, "is_dir", lambda path: path.parent == root)
    scan = Mock(return_value=nullcontext(inventory))
    monkeypatch.setattr(dataset_inventory, "scandir", scan)
    monkeypatch.setattr(Path, "iterdir", children)
    page = await service.ListDatasets(rpc.ListDatasetsRequest(limit=limit), context)
    size = DEFAULT_PAGE_SIZE if limit is None else limit
    assert len(page.datasets) == size
    assert page.total == count
    assert page.datasets_dir == str(root)
    assert page.next_cursor == encode_cursor(f"d{size - 1:04}")
    last = await service.ListDatasets(
        rpc.ListDatasetsRequest(limit=MAX_PAGE_SIZE, cursor=page.next_cursor), context
    )
    assert scan.call_args_list == [call(root), call(root)]
    assert last.datasets[0] == rpc.DatasetSummary(
        name=f"d{size:04}", path=f"/datasets/d{size:04}", num_items=size
    )
    assert last.total == count
    assert len(last.datasets) == count - size
    assert not last.HasField("next_cursor")


async def test_equal_time_training_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use job ID to break timestamp ties, even when a prior job disappears."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(USER_ROLE))
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    ids = tuple(f"job-{index:03}" for index in range(training.DEFAULT_JOBS_PAGE + 1))
    store = training.JobStore[training.TrainingStatusResponse]()
    monkeypatch.setattr(training, "training_jobs", store)
    for job_id in ids:
        store.add(
            job_id,
            training.TrainingStatusResponse(
                job_id=job_id,
                status=training.JobStatus.QUEUED,
                progress=0,
                current_epoch=None,
                total_epochs=None,
                current_metrics=None,
                final_results=None,
                error=None,
                created_at=stamp,
                started_at=None,
                completed_at=None,
            ),
        )
    page = await service.ListTrainingJobs(rpc.ListTrainingJobsRequest(), context)
    assert [job.job_id for job in page.jobs] == list(reversed(ids[1:]))
    assert page.total == len(ids)
    assert page.next_cursor == encode_cursor(stamp.isoformat(), ids[1])
    store.remove(ids[1])
    after = await service.ListTrainingJobs(
        rpc.ListTrainingJobsRequest(cursor=page.next_cursor), context
    )
    assert [job.job_id for job in after.jobs] == [ids[0]]
    assert after.total == len(ids) - 1
    assert not after.HasField("next_cursor")


@pytest.mark.parametrize("operation", ["load", "activate", "unload"])
async def test_model_writes_refuse_viewers(monkeypatch: pytest.MonkeyPatch, operation: str) -> None:
    """Reject viewer tokens before checking model paths or reading the registry."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    manager = app.state.model_manager = Mock()
    context = _context(signer.token(USER_ROLE))
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    with pytest.raises(aio.AbortError):
        if operation == "load":
            await service.LoadModel(rpc.LoadModelRequest(model_path="private.keras"), context)
        elif operation == "activate":
            await service.ActivateModel(rpc.ActivateModelRequest(model_name="private"), context)
        else:
            await service.UnloadModel(rpc.UnloadModelRequest(model_name="private"), context)
    context.abort.assert_awaited_once_with(StatusCode.PERMISSION_DENIED, "Insufficient role")
    assert not manager.mock_calls


@pytest.mark.parametrize(
    "name", [None, "chosen", "a" * 255], ids=["filename", "custom", "max-bytes"]
)
async def test_model_registry_operations(monkeypatch: pytest.MonkeyPatch, name: str | None) -> None:
    """Use the same manager and preserve the caller's optional model alias."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(CREATOR_ROLE))
    app = FastAPI()
    manager = app.state.model_manager = Mock()
    path = Path("/models/example.keras")
    manager.discover_models.return_value = [path]
    manager.load_model.return_value = loaded = name or path.stem
    monkeypatch.setattr(
        grpc_trial.models, "_get_allowed_model_dirs", Mock(return_value=[path.parent])
    )
    monkeypatch.setattr(Path, "resolve", lambda self: self)
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    files = await service.DiscoverModels(
        rpc.DiscoverModelsRequest(), _context(signer.token(USER_ROLE))
    )
    assert files == rpc.DiscoverModelsResponse(model_files=[str(path)], count=1)
    result = await service.LoadModel(
        rpc.LoadModelRequest(model_path=str(path), model_name=name), context
    )
    assert result == rpc.LoadModelResponse(model_name=loaded, message="Model loaded successfully")
    active = await service.ActivateModel(rpc.ActivateModelRequest(model_name=loaded), context)
    assert active.message == f"Model '{loaded}' is now active"
    removed = await service.UnloadModel(rpc.UnloadModelRequest(model_name=loaded), context)
    assert removed.message == f"Model '{loaded}' unloaded successfully"
    assert manager.mock_calls == [
        call.discover_models(),
        call.load_model(path, name),
        call.set_current_model(loaded),
        call.unload_model(loaded),
    ]


@pytest.mark.parametrize(
    ("operation", "name"),
    [
        ("load", "discover"),
        ("stem", "discover.keras"),
        ("load", "team/model"),
        ("load", "."),
        ("load", ".."),
        ("load", ""),
        ("load", " \t"),
        ("path", " "),
        ("stem", "  .keras"),
        ("activate", " "),
        ("unload", ""),
    ],
)
async def test_model_writes_reject_unusable_values(
    monkeypatch: pytest.MonkeyPatch, operation: str, name: str
) -> None:
    """Reject empty paths and names that cannot be addressed by both transports."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(CREATOR_ROLE))
    context.code.return_value = StatusCode.INVALID_ARGUMENT
    app = FastAPI()
    manager = app.state.model_manager = Mock()
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    with pytest.raises(aio.AbortError):
        if operation == "stem":
            monkeypatch.setattr(
                grpc_trial.models, "_get_allowed_model_dirs", lambda: [Path("/models").resolve()]
            )
            await service.LoadModel(rpc.LoadModelRequest(model_path=f"/models/{name}"), context)
        elif operation == "load":
            await service.LoadModel(
                rpc.LoadModelRequest(model_path="/models/model.keras", model_name=name), context
            )
        elif operation == "path":
            await service.LoadModel(rpc.LoadModelRequest(model_path=name), context)
        elif operation == "activate":
            await service.ActivateModel(rpc.ActivateModelRequest(model_name=name), context)
        else:
            await service.UnloadModel(rpc.UnloadModelRequest(model_name=name), context)
    detail = (
        "Invalid model path or name"
        if operation in {"load", "path", "stem"}
        else "Model name required"
    )
    context.abort.assert_awaited_once_with(StatusCode.INVALID_ARGUMENT, detail)
    assert not manager.mock_calls


@pytest.mark.parametrize("operation", ["activate", "unload"])
async def test_missing_models_hide_registry_details(
    monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """Return a stable status without echoing the submitted name or lookup details."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(CREATOR_ROLE))
    app = FastAPI()
    manager = app.state.model_manager = Mock()
    manager.set_current_model.side_effect = ValueError("private-name")
    manager.unload_model.side_effect = ValueError("private-name")
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    with pytest.raises(aio.AbortError):
        if operation == "activate":
            await service.ActivateModel(
                rpc.ActivateModelRequest(model_name="private-name"), context
            )
        else:
            await service.UnloadModel(rpc.UnloadModelRequest(model_name="private-name"), context)
    context.abort.assert_awaited_once_with(StatusCode.NOT_FOUND, "Resource not found")


@pytest.mark.parametrize("alias", ["a" * 256, "猫" * 86], ids=["ascii-256", "unicode-258-bytes"])
async def test_model_alias_must_fit_cursor(monkeypatch: pytest.MonkeyPatch, alias: str) -> None:
    """Refuse an unpageable alias before the expensive model load."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    manager = app.state.model_manager = Mock()
    manager.load_model.return_value = alias
    monkeypatch.setattr(
        grpc_trial.models, "_get_allowed_model_dirs", Mock(return_value=[Path("/models")])
    )
    monkeypatch.setattr(Path, "resolve", lambda self: self)
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    context = _context(signer.token(CREATOR_ROLE))
    with pytest.raises(aio.AbortError):
        await service.LoadModel(
            rpc.LoadModelRequest(model_path="/models/model.keras", model_name=alias), context
        )
    context.abort.assert_awaited_once_with(StatusCode.INVALID_ARGUMENT, "Model name too long")
    manager.load_model.assert_not_called()


@pytest.mark.parametrize("names", [(), ("a", "bad", "a")], ids=["registry", "explicit-dedup"])
async def test_compare_predictions(
    monkeypatch: pytest.MonkeyPatch, names: tuple[str, ...], caplog: pytest.LogCaptureFixture
) -> None:
    """A failed model leaves successful scores intact and duplicate names run once."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    app.state.model_manager = Mock(models={"a": Mock(), "bad": Mock()} if not names else {})
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    result = PredictionResponse(
        class_name="b", confidence=0.75, probabilities={"a": 0.25, "b": 0.75}, model_name="a"
    )
    predict = AsyncMock(side_effect=[(result, b"image", None), ValueError("private")])
    monkeypatch.setattr(grpc_trial, "predict_bytes", predict)
    request = rpc.ComparePredictionsRequest(
        image=b"image", image_name="scan.jpg", model_names=names
    )
    response = await service.ComparePredictions(request, _context(signer.token(USER_ROLE)))
    (record,) = (r for r in caplog.records if r.name == "img_classifier_api.comparison")
    assert record.getMessage() == "Inference failed during model comparison"
    assert record.exc_info is not None
    kind, error, trace = record.exc_info
    assert kind is RuntimeError
    assert str(error) == "Prediction failed"
    assert trace is not None
    assert "private" not in caplog.text
    upload = EncodedImage(b"image")
    assert predict.await_args_list == [call(app, upload, "a"), call(app, upload, "bad")]
    assert predict.await_args_list[0].args[1] is predict.await_args_list[1].args[1]
    assert response == rpc.ComparePredictionsResponse(
        image_name="scan.jpg",
        predictions={
            "a": PredictResponse(
                class_name="b",
                confidence=0.75,
                probabilities={"a": 0.25, "b": 0.75},
                model_name="a",
            ),
            "bad": PredictResponse(class_name="ERROR", model_name="bad"),
        },
    )


async def test_compare_full_utf8_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    """A full envelope still yields one error for a repeated unknown model."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    predict = AsyncMock(side_effect=ValueError("unknown model"))
    monkeypatch.setattr(grpc_trial, "predict_bytes", predict)
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    name = "界" * 512
    request = rpc.ComparePredictionsRequest(
        image=b"a", image_name="n" * 492, model_names=(name,) * 5
    )
    assert request.ByteSize() - len(request.image) == 8192
    response = await service.ComparePredictions(request, _context(signer.token(USER_ROLE)))
    predict.assert_awaited_once_with(app, EncodedImage(b"a"), name)
    assert response == rpc.ComparePredictionsResponse(
        image_name=request.image_name,
        predictions={name: PredictResponse(class_name="ERROR", model_name=name)},
    )


@pytest.mark.parametrize(
    ("image", "filename", "names", "code", "detail"),
    [
        pytest.param(
            b"a",
            "",
            (),
            StatusCode.INVALID_ARGUMENT,
            "No models available for comparison",
            id="empty-registry",
        ),
        pytest.param(
            b"a",
            "n" * 8187,
            (),
            StatusCode.INVALID_ARGUMENT,
            "No models available for comparison",
            id="exact-envelope",
        ),
        pytest.param(
            b"ab", "", (), StatusCode.RESOURCE_EXHAUSTED, "Upload limit exceeded", id="image"
        ),
        pytest.param(
            b"a",
            "n" * 8188,
            (),
            StatusCode.RESOURCE_EXHAUSTED,
            "Upload limit exceeded",
            id="envelope",
        ),
        # Five framed UTF-8 names take 7,695 bytes. The two bytes framing the
        # image and three framing the filename leave 492 bytes at the boundary.
        pytest.param(
            b"a",
            "n" * 493,
            ("界" * 512,) * 5,
            StatusCode.RESOURCE_EXHAUSTED,
            "Upload limit exceeded",
            id="duplicate-utf8-models-one-byte-over",
        ),
    ],
)
async def test_compare_rejects_before_inference(
    monkeypatch: pytest.MonkeyPatch,
    image: bytes,
    filename: str,
    names: tuple[str, ...],
    code: StatusCode,
    detail: str,
) -> None:
    """Bound both the encoded image and the remaining request metadata."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    monkeypatch.setenv("IMG_CLASSIFIER_MAX_UPLOAD_BYTES", "1")
    app = FastAPI()
    app.state.model_manager = Mock(models={})
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    context = _context(signer.token(USER_ROLE))
    with pytest.raises(aio.AbortError):
        await service.ComparePredictions(
            rpc.ComparePredictionsRequest(image=image, image_name=filename, model_names=names),
            context,
        )
    context.abort.assert_awaited_once_with(code, detail)


async def test_empty_comparison_detail() -> None:
    """The shared HTTP error must explain why selection failed."""
    app = FastAPI()
    app.state.model_manager = Mock(models={})
    with pytest.raises(HTTPException) as caught:
        await compare_models(app, "scan.jpg", None, AsyncMock())
    assert caught.value.status_code == 400
    assert caught.value.detail == "No models available for comparison"


async def test_comparison_requires_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reject forged credentials before accessing the model registry."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    context = _context("invalid")
    with pytest.raises(aio.AbortError):
        await service.ComparePredictions(rpc.ComparePredictionsRequest(), context)
    context.abort.assert_awaited_once_with(StatusCode.UNAUTHENTICATED, "Invalid credentials")


@pytest.mark.parametrize("operation", ["inspect", "delete"])
async def test_dataset_rpc_refuses_viewers(monkeypatch: pytest.MonkeyPatch, operation: str) -> None:
    """Match the HTTP creator policy before filesystem access."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    inspect_dataset = AsyncMock()
    delete = AsyncMock()
    monkeypatch.setattr(training, "get_dataset_info", inspect_dataset)
    monkeypatch.setattr(datasets, "delete_dataset", delete)
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    context = _context(signer.token(USER_ROLE))
    with pytest.raises(aio.AbortError):
        if operation == "inspect":
            await service.GetDatasetInfo(rpc.GetDatasetInfoRequest(dataset_path="private"), context)
        else:
            await service.DeleteDataset(rpc.DeleteDatasetRequest(dataset_name="private"), context)
    context.abort.assert_awaited_once_with(StatusCode.PERMISSION_DENIED, "Insufficient role")
    inspect_dataset.assert_not_called()
    delete.assert_not_called()


@pytest.mark.parametrize("shape", [None, (24, 32, 3)], ids=["undecodable", "rgb"])
async def test_dataset_rpc_metadata(
    monkeypatch: pytest.MonkeyPatch, shape: tuple[int, ...] | None
) -> None:
    """Transfer every property and represent an absent image shape by an empty list."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    info = training.DatasetInfoResponse(
        dataset_path="/datasets/a",
        has_train_test_split=True,
        num_classes=2,
        class_names=["a", "b"],
        total_images=7,
        class_distribution={"a": 3, "b": 4},
        sample_image_shape=shape,
        recommended_complexity=ArchitectureComplexity.MEDIUM,
        is_balanced=True,
    )
    inspect_dataset = AsyncMock(return_value=info)
    monkeypatch.setattr(training, "get_dataset_info", inspect_dataset)
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    response = await service.GetDatasetInfo(
        rpc.GetDatasetInfoRequest(dataset_path="a"), _context(signer.token(CREATOR_ROLE))
    )
    inspect_dataset.assert_awaited_once_with(training.DatasetInfoRequest(dataset_path="a"))
    assert response == rpc.GetDatasetInfoResponse(
        dataset_path="/datasets/a",
        has_train_test_split=True,
        num_classes=2,
        class_names=["a", "b"],
        total_images=7,
        class_distribution={"a": 3, "b": 4},
        sample_image_shape=shape or (),
        recommended_complexity="medium",
        is_balanced=True,
    )


async def test_dataset_rpc_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the shared deletion guard and forward the exact confirmation."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    delete = AsyncMock(return_value=MessageResponse(message="deleted"))
    monkeypatch.setattr(datasets, "delete_dataset", delete)
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    response = await service.DeleteDataset(
        rpc.DeleteDatasetRequest(dataset_name="a"), _context(signer.token(CREATOR_ROLE))
    )
    delete.assert_awaited_once_with("a")
    assert response.message == "deleted"


@pytest.mark.parametrize("key", [None, "key-1"], ids=["independent", "replay"])
async def test_start_download(monkeypatch: pytest.MonkeyPatch, key: str | None) -> None:
    """Start background work once per key and preserve explicitly false extraction."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    app.state.idempotency = IdempotencyStore()
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    request = rpc.StartDownloadRequest(
        url="https://example.com/data.zip",
        name="sample",
        extract=False,
        authorization="Bearer origin",
        idempotency_key=key,
    )
    runner = AsyncMock()
    monkeypatch.setattr(datasets, "_run_url_download", runner)
    monkeypatch.setattr(datasets, "_safe_dataset_path", Mock())
    monkeypatch.setattr(datasets, "_datasets_dir", Mock(return_value=Path("/datasets")))
    monkeypatch.setattr(datasets, "download_jobs", JobStore())
    async with service.workers:
        first = await service.StartDownload(request, _context(signer.token(CREATOR_ROLE)))
        repeat = await service.StartDownload(request, _context(signer.token(CREATOR_ROLE)))
    assert first.status == "queued"
    assert first.job_id
    assert first.message == "Dataset download queued"
    assert datetime.fromisoformat(first.created_at).tzinfo == UTC
    assert not first.replayed
    assert repeat.replayed is (key is not None)
    assert (repeat.job_id == first.job_id) is (key is not None)
    assert runner.await_count == (2 if key is None else 1)
    expected = datasets.DownloadUrlRequest(
        url=request.url, name="sample", extract=False, authorization="Bearer origin"
    )
    assert runner.await_args_list[0] == call(first.job_id, expected)
    if key is not None:
        stored = app.state.idempotency.begin(
            ("POST", "/api/v1/datasets/download/url", key),
            hashlib.sha256(expected.model_dump_json().encode()).hexdigest(),
        )
        assert isinstance(stored, StoredResponse)
        assert stored.status == 200
        assert stored.media_type == "application/json"
        assert datasets.DownloadJobResponse.model_validate_json(stored.body).job_id == first.job_id
        assert repeat.created_at == first.created_at


@pytest.mark.parametrize(
    ("role", "key", "url", "code", "detail"),
    [
        (USER_ROLE, "ok", "bad", StatusCode.PERMISSION_DENIED, "Insufficient role"),
        (CREATOR_ROLE, "ok", "", StatusCode.INVALID_ARGUMENT, "Invalid download request"),
        (
            CREATOR_ROLE,
            "",
            "https://example.com/data",
            StatusCode.INVALID_ARGUMENT,
            "Invalid idempotency key",
        ),
        (
            CREATOR_ROLE,
            "key",
            "http://private/data",
            StatusCode.INVALID_ARGUMENT,
            "Invalid download request",
        ),
    ],
)
async def test_download_submission_errors(
    monkeypatch: pytest.MonkeyPatch, role: str, key: str, url: str, code: StatusCode, detail: str
) -> None:
    """Deny invalid submissions without leaking input, storing a receipt or scheduling work."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    app.state.idempotency = IdempotencyStore()
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    context = _context(signer.token(role))
    with pytest.raises(aio.AbortError):
        await service.StartDownload(rpc.StartDownloadRequest(url=url, idempotency_key=key), context)
    context.abort.assert_awaited_once_with(code, detail)
    assert len(app.state.idempotency) == 0


@pytest.mark.parametrize("conflict", [False, True], ids=["in-progress", "different-body"])
async def test_download_reserved_key(monkeypatch: pytest.MonkeyPatch, conflict: bool) -> None:
    """Recognize compact HTTP payloads and keep defaults out of the fingerprint."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    store = app.state.idempotency = IdempotencyStore()
    url = "https://example.com/data.zip"
    store.begin(
        ("POST", "/api/v1/datasets/download/url", "shared"),
        hashlib.sha256(b'{"url":"https://example.com/data.zip"}').hexdigest(),
    )
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    request = rpc.StartDownloadRequest(
        url=url, idempotency_key="shared", name="data" if conflict else None
    )
    context = _context(signer.token(CREATOR_ROLE))
    with pytest.raises(aio.AbortError):
        await service.StartDownload(request, context)
    if conflict:
        context.abort.assert_awaited_once_with(StatusCode.ALREADY_EXISTS, "Idempotency key reused")
    else:
        context.abort.assert_awaited_once_with(StatusCode.ABORTED, "Request in progress")
    assert len(store) == 1


@pytest.mark.parametrize("explicit", [False, True], ids=["defaults", "overrides"])
async def test_rpc_start_training(monkeypatch: pytest.MonkeyPatch, explicit: bool) -> None:
    """Submit validated options once and replay the same receipt after a retry."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    store = app.state.idempotency = IdempotencyStore()
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    request = rpc.StartTrainingRequest(
        dataset_path="mine",
        project_name="trial",
        idempotency_key="train",
        num_epochs=3 if explicit else None,
        learning_rate=0.02 if explicit else None,
        batch_size=4 if explicit else None,
        data_percent=0.5 if explicit else None,
        architecture_complexity="simple" if explicit else None,
        dropout_rate=0 if explicit else None,
    )
    if explicit:
        request.use_model_checkpoint = False
    assert request.HasField("use_model_checkpoint") is explicit
    runner = AsyncMock()
    monkeypatch.setattr(training, "run_training_job", runner)
    monkeypatch.setattr(training, "training_jobs", JobStore())
    monkeypatch.setattr(
        training, "_confined_dataset_path", Mock(return_value=Path("/datasets/mine"))
    )
    monkeypatch.setattr(Path, "exists", lambda self: True)
    async with service.workers:
        first = await service.StartTraining(request, _context(signer.token(CREATOR_ROLE)))
        retry = await service.StartTraining(request, _context(signer.token(CREATOR_ROLE)))
    assert first.job_id
    assert first.status == "queued"
    assert first.message == "Training job has been queued and will start shortly"
    assert datetime.fromisoformat(first.created_at).tzinfo == UTC
    assert first.replayed is False
    assert retry.replayed and retry.job_id == first.job_id and retry.created_at == first.created_at
    runner.assert_awaited_once()
    assert runner.await_args is not None
    job_id, body = runner.await_args.args
    assert job_id == first.job_id
    assert body.dataset_path == "/datasets/mine"
    assert body.project_name == "trial"
    assert body.num_epochs == (3 if explicit else 25)
    assert body.learning_rate == (0.02 if explicit else 0.001)
    assert body.batch_size == (4 if explicit else 32)
    assert body.data_percent == (0.5 if explicit else 1.0)
    assert body.dropout_rate == (0.0 if explicit else 0.3)
    assert body.use_model_checkpoint is (not explicit)
    assert body.architecture_complexity.value == ("simple" if explicit else "auto")
    assert len(store) == 1


@pytest.mark.parametrize("operation", ["start", "cancel"])
async def test_training_writes_deny_viewers(
    monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """Authorization precedes request parsing and job access for both writes."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    context = _context(signer.token(USER_ROLE))
    with pytest.raises(aio.AbortError):
        if operation == "start":
            await service.StartTraining(rpc.StartTrainingRequest(), context)
        else:
            await service.CancelTraining(rpc.CancelTrainingRequest(job_id="private"), context)
    context.abort.assert_awaited_once_with(StatusCode.PERMISSION_DENIED, "Insufficient role")


@pytest.mark.parametrize("epochs", [0, 201], ids=["zero", "over-limit"])
async def test_rpc_training_limits(monkeypatch: pytest.MonkeyPatch, epochs: int) -> None:
    """An explicit invalid option must not silently become the default."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    app.state.idempotency = IdempotencyStore()
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    context = _context(signer.token(CREATOR_ROLE))
    request = rpc.StartTrainingRequest(
        dataset_path="mine", project_name="trial", num_epochs=epochs, idempotency_key="train"
    )
    with pytest.raises(aio.AbortError):
        await service.StartTraining(request, context)
    context.abort.assert_awaited_once_with(StatusCode.INVALID_ARGUMENT, "Invalid training request")
    assert len(app.state.idempotency) == 0


async def test_rpc_cancel_training(monkeypatch: pytest.MonkeyPatch) -> None:
    """Invoke cancellation on the shared job and preserve its confirmation."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    cancel = AsyncMock(return_value=MessageResponse(message="cancelled"))
    monkeypatch.setattr(training, "cancel_training_job", cancel)
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), Mock()))
    response = await service.CancelTraining(
        rpc.CancelTrainingRequest(job_id="selected"), _context(signer.token(CREATOR_ROLE))
    )
    cancel.assert_awaited_once_with("selected")
    assert response.message == "cancelled"


@pytest.mark.parametrize("key", [None, "existing"], ids=["no-key", "http-in-progress"])
async def test_training_key_scope(monkeypatch: pytest.MonkeyPatch, key: str | None) -> None:
    """A missing key reaches validation while a reserved HTTP key blocks a duplicate start."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    store = app.state.idempotency = IdempotencyStore()
    store.begin(
        ("POST", "/api/v1/training/start", "existing"),
        hashlib.sha256(b'{"dataset_path":"mine","project_name":"trial"}').hexdigest(),
    )
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    context = _context(signer.token(CREATOR_ROLE))
    request = rpc.StartTrainingRequest(
        dataset_path="mine", project_name="trial", idempotency_key=key
    )
    submit = AsyncMock(side_effect=HTTPException(404, "private"))
    monkeypatch.setattr(training, "start_training_job", submit)
    with pytest.raises(aio.AbortError):
        await service.StartTraining(request, context)
    if key is None:
        context.abort.assert_awaited_once_with(StatusCode.NOT_FOUND, "Resource not found")
        submit.assert_awaited_once()
    else:
        context.abort.assert_awaited_once_with(StatusCode.ABORTED, "Request in progress")
        submit.assert_not_called()
    assert len(store) == 1


@pytest.mark.parametrize("valid", [True, False], ids=["valid-image", "invalid-image"])
def test_comparison_reuses_decoded_pixels(monkeypatch: pytest.MonkeyPatch, valid: bool) -> None:
    """Share a color decode, including malformed inputs, only inside one request."""
    import cv2
    import numpy as np

    pixels = np.zeros((2, 3, 3), dtype=np.uint8) if valid else None
    decode = Mock(return_value=pixels)
    monkeypatch.setattr(cv2, "imdecode", decode)
    raw = bytes(range(16))
    for index in range(2):
        upload = EncodedImage(raw)
        for _ in range(5):
            assert upload.pixels is pixels
        assert decode.call_count == index + 1
        encoded, mode = decode.call_args.args
        np.testing.assert_array_equal(encoded, np.arange(16, dtype=np.uint8), strict=True)
        assert mode == cv2.IMREAD_COLOR


@pytest.mark.parametrize("failure", [False, True], ids=["success", "origin-error"])
async def test_signed_download_privacy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failure: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """A signed fetch must expose no credentials in HTTP, gRPC or streamed status."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    app = FastAPI()
    app.state.idempotency = IdempotencyStore()
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    url = "https://example.com/sample.zip?signature=private-value#secret-fragment"
    origin = Mock(side_effect=RuntimeError(url) if failure else None)
    monkeypatch.setattr(datasets, "_download_file", origin)
    monkeypatch.setattr(datasets, "_datasets_dir", lambda: tmp_path)
    monkeypatch.setattr(datasets, "download_jobs", JobStore())
    token = signer.token(CREATOR_ROLE)
    async with service.workers:
        job = await service.StartDownload(
            rpc.StartDownloadRequest(url=url, extract=False), _context(token)
        )
    origin.assert_called_once_with(url, ANY, {})
    staging = origin.call_args.args[1]
    assert staging.parent == tmp_path
    assert staging != tmp_path / "sample.zip"
    assert not staging.exists()
    http = await datasets.get_download_status(job.job_id)
    response = await service.GetDownloadStatus(
        rpc.GetDownloadStatusRequest(job_id=job.job_id), _context(token)
    )
    read = response.snapshot
    events = service.WatchDownload(WatchDownloadRequest(job_id=job.job_id), _context(token))
    assert [event async for event in events] == [read]
    assert read.status == http.status == ("failed" if failure else "completed")
    if not failure:
        assert read.dataset_name == http.dataset_name == "sample"
        assert read.dataset_path == http.dataset_path == str(tmp_path / "sample.zip")
    for secret in ("private-value", "secret-fragment"):
        assert secret not in http.model_dump_json()
        assert secret not in str(read)
        assert secret not in caplog.text


@pytest.mark.parametrize(
    "filename",
    [
        pytest.param("discover.keras", id="reserved-stem"),
        pytest.param("  .keras", id="blank-stem"),
        pytest.param("model.keras", id="valid-stem"),
    ],
)
async def test_forbidden_model_path_precedes_stem_validation(
    monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    """Deny loading outside the configured roots regardless of the inferred alias."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(CREATOR_ROLE))
    context.code.return_value = StatusCode.PERMISSION_DENIED
    app = FastAPI()
    manager = app.state.model_manager = Mock()
    service = ClassifierService(app, AsyncMock(), Telemetry(MagicMock(), Mock()))
    monkeypatch.setattr(grpc_trial.models, "_get_allowed_model_dirs", lambda: [Path("/models")])
    with pytest.raises(aio.AbortError):
        await service.LoadModel(rpc.LoadModelRequest(model_path=f"/outside/{filename}"), context)
    context.abort.assert_awaited_once_with(StatusCode.PERMISSION_DENIED, ANY)
    assert not manager.mock_calls
