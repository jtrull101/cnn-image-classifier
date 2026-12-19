"""Bound the opt-in transport and reject ambiguous bearer credentials."""

import asyncio
import uuid
from contextlib import aclosing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import ANY, AsyncMock, MagicMock, Mock, call

import grpc
import pytest
from classifier.v1.classifier_pb2 import (
    GetHealthRequest,
    GetHealthResponse,
    PredictRequest,
    PredictResponse,
    WatchDownloadRequest,
)
from fastapi import FastAPI
from fastapi.security import HTTPAuthorizationCredentials
from grpc import StatusCode, aio
from oidc_tokens import USER_ROLE, Signer
from opentelemetry.trace import SpanKind, get_current_span

from img_classifier_api import grpc_trial
from img_classifier_api.compute_device import DeviceKind
from img_classifier_api.grpc_trial import ClassifierService, bearer_token, grpc_address
from img_classifier_api.routers.datasets import (
    DownloadJobStatus,
    DownloadStatusResponse,
    download_events,
    download_jobs,
    publish_download_status,
)
from img_classifier_api.schemas import HealthCheckResponse, PredictionResponse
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


@pytest.mark.parametrize("terminal", [True, False], ids=["terminal", "cancel"])
async def test_download_stream_releases_subscription(
    monkeypatch: pytest.MonkeyPatch, terminal: bool
) -> None:
    """A snapshot precedes updates, and both terminal and cancelled streams release the queue."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = Mock(spec=aio.ServicerContext)
    context.invocation_metadata.return_value = (
        ("authorization", f"Bearer {signer.token(USER_ROLE)}"),
    )
    context.time_remaining.return_value = 10
    meter = Mock()
    duration = meter.get_meter.return_value.create_histogram.return_value
    service = ClassifierService(FastAPI(), AsyncMock(), Telemetry(MagicMock(), meter))
    job_id = uuid.uuid4().hex
    created = datetime(2026, 1, 1, tzinfo=UTC)
    job = DownloadStatusResponse(
        job_id=job_id,
        status=DownloadJobStatus.RUNNING,
        message=None,
        dataset_name=None,
        dataset_path=None,
        error=None,
        created_at=created,
        completed_at=None,
    )
    download_jobs.add(job_id, job)
    try:
        request = WatchDownloadRequest(job_id=job_id)
        async with asyncio.timeout(5), aclosing(service.WatchDownload(request, context)) as events:
            first = await anext(events)
            assert first.job_id == job_id
            assert first.status == "running"
            assert first.created_at == created.isoformat()
            assert not first.HasField("completed_at")
            assert download_events.subscriber_count(job_id) == 1
            if terminal:
                download_jobs.update(
                    job_id, status=DownloadJobStatus.COMPLETED, completed_at=created
                )
                publish_download_status(job_id)
                final = await anext(events)
                assert final.status == "completed"
                assert final.completed_at == created.isoformat()
                with pytest.raises(StopAsyncIteration):
                    await anext(events)
            else:
                # Schedule cancellation behind the read so it reaches the empty queue first.
                pending = asyncio.ensure_future(anext(events))
                asyncio.get_running_loop().call_soon(pending.cancel)
                with pytest.raises(asyncio.CancelledError):
                    await pending
                assert download_events.subscriber_count(job_id) == 0
                assert duration.record.call_args.args[1]["rpc.status"] == "CANCELLED"
    finally:
        download_jobs.remove(job_id)
    assert download_events.subscriber_count(job_id) == 0


def _context(token: str) -> Mock:
    """Build a call with a real trace parent and a bounded deadline."""
    context = Mock(spec=aio.ServicerContext)
    context.invocation_metadata.return_value = (
        ("authorization", f"Bearer {token}"),
        ("traceparent", "00-1234567890abcdef1234567890abcdef-1122334455667788-01"),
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
    service = ClassifierService(FastAPI(), health, Telemetry(MagicMock(), Mock()))
    with pytest.raises(aio.AbortError):
        if failure == "missing-job":
            await anext(service.WatchDownload(WatchDownloadRequest(job_id="absent"), context))
        else:
            await service.GetHealth(GetHealthRequest(), context)
    context.abort.assert_awaited_once_with(status, detail)
    health.assert_not_awaited()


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


async def test_listener_configuration_and_drain(monkeypatch: pytest.MonkeyPatch) -> None:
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
    with pytest.raises(RuntimeError, match="lifespan interrupted"):
        async with grpc_trial.grpc_listener(app, health, telemetry) as port:
            assert port == 50051
            server.start.assert_awaited_once_with()
            raise RuntimeError("lifespan interrupted")
    server.stop.assert_awaited_once_with(5)
    create.assert_called_once_with(
        options=(("grpc.max_receive_message_length", 4352), ("grpc.so_reuseport", 0))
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


async def test_internal_error_hides_cause(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Keep sensitive details out of both the RPC status and the formatted server traceback."""
    signer = Signer.generate()
    signer.trust(monkeypatch)
    context = _context(signer.token(USER_ROLE))
    health = AsyncMock(side_effect=ValueError("sentinel-secret"))
    service = ClassifierService(FastAPI(), health, Telemetry(MagicMock(), Mock()))
    with pytest.raises(aio.AbortError):
        await service.GetHealth(GetHealthRequest(), context)
    context.abort.assert_awaited_once_with(StatusCode.INTERNAL, "Classifier request failed")
    assert "gRPC GetHealth failed" in caplog.text
    assert "sentinel-secret" not in caplog.text
