"""Opt-in HealthScanAI transport sharing the HTTP application's models and jobs."""

import asyncio
import logging
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from time import monotonic
from typing import override

import grpc
from classifier.v1 import classifier_pb2 as messages
from classifier.v1 import classifier_pb2_grpc as services
from fastapi import FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from grpc import StatusCode, aio
from opentelemetry.trace import SpanKind
from opentelemetry.trace import StatusCode as SpanStatus
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from img_classifier_api.auth import load_oidc_settings, require_user
from img_classifier_api.routers import training
from img_classifier_api.routers.datasets import (
    DownloadStatusResponse,
    get_download_status,
    stream_download_events,
)
from img_classifier_api.routers.predictions import predict_bytes
from img_classifier_api.schemas import HealthCheckResponse
from img_classifier_api.telemetry import Telemetry
from img_classifier_api.upload_limit import max_upload_bytes

logger = logging.getLogger(__name__)
_BEARER = re.compile(r"bearer (\S+)", re.IGNORECASE)
_ADDRESS = "IMG_CLASSIFIER_GRPC_ADDRESS"
_TLS_DIR = "IMG_CLASSIFIER_GRPC_TLS_DIR"
_ENVELOPE_BYTES = 4096
_DRAIN_SECONDS = 5
_SERVICE = "classifier.v1.ClassifierService"
_FAILURES = {
    400: (StatusCode.INVALID_ARGUMENT, "Invalid image"),
    401: (StatusCode.UNAUTHENTICATED, "Invalid credentials"),
    403: (StatusCode.PERMISSION_DENIED, "Insufficient role"),
    404: (StatusCode.NOT_FOUND, "Resource not found"),
    413: (StatusCode.RESOURCE_EXHAUSTED, "Upload limit exceeded"),
    503: (StatusCode.UNAVAILABLE, "Identity provider unavailable"),
}
_INTERNAL = (StatusCode.INTERNAL, "Classifier request failed")
type Health = Callable[[], Awaitable[HealthCheckResponse]]


def grpc_address(env: Mapping[str, str]) -> str | None:
    """Keep the trial disabled by default and reject the HTTP development bypass."""
    address = env.get(_ADDRESS, "").strip()
    if not address:
        return None
    if load_oidc_settings(env) is None:
        raise ValueError("gRPC requires OIDC authentication")
    return address


def bearer_token(metadata: Iterable[tuple[str, str | bytes]]) -> str | None:
    """Reject duplicate, missing, binary or malformed authorization values."""
    values = tuple(value for key, value in metadata if key == "authorization")
    if len(values) != 1 or not isinstance(values[0], str):
        return None
    match = _BEARER.fullmatch(values[0])
    return match.group(1) if match else None


async def _authenticate(context: aio.ServicerContext) -> None:
    """Require bounded calls and apply the same Keycloak role policy as HTTP reads."""
    if context.time_remaining() is None:
        await context.abort(StatusCode.INVALID_ARGUMENT, "Deadline required")
    token = bearer_token(context.invocation_metadata() or ())
    if token is None:
        await context.abort(StatusCode.UNAUTHENTICATED, "Bearer token required")
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    await asyncio.to_thread(require_user, credentials)


def _download_snapshot(event: DownloadStatusResponse) -> messages.WatchDownloadResponse:
    """Use the identical representation for a download read and a streamed event."""
    return messages.WatchDownloadResponse(
        job_id=event.job_id,
        status=event.status.value,
        message=event.message,
        dataset_name=event.dataset_name,
        dataset_path=event.dataset_path,
        error=event.error,
        created_at=event.created_at.isoformat(),
        completed_at=event.completed_at.isoformat() if event.completed_at else None,
    )


def _training_snapshot(job: training.TrainingStatusResponse) -> messages.TrainingSnapshot:
    """Preserve missing scores and timestamps separately from zero values."""
    metrics = job.current_metrics
    results = job.final_results
    return messages.TrainingSnapshot(
        job_id=job.job_id,
        status=job.status.value,
        progress=job.progress,
        current_epoch=job.current_epoch,
        total_epochs=job.total_epochs,
        current_metrics=messages.TrainingMetrics(
            epoch=metrics.epoch,
            loss=metrics.loss,
            accuracy=metrics.accuracy,
            val_loss=metrics.val_loss,
            val_accuracy=metrics.val_accuracy,
        )
        if metrics
        else None,
        final_results=messages.TrainingResults(
            accuracy=results.accuracy,
            loss=results.loss,
            train_accuracy=results.train_accuracy,
            train_loss=results.train_loss,
            val_accuracy=results.val_accuracy,
            val_loss=results.val_loss,
            test_accuracy=results.test_accuracy,
            test_loss=results.test_loss,
            model_path=results.model_path,
        )
        if results
        else None,
        error=job.error,
        created_at=job.created_at.isoformat(),
        started_at=job.started_at.isoformat() if job.started_at else None,
        completed_at=job.completed_at.isoformat() if job.completed_at else None,
    )


class ClassifierService(services.ClassifierServiceServicer):
    """Serve the read-only trial methods without a second model or HTTP client."""

    def __init__(self, app: FastAPI, health: Health, telemetry: Telemetry) -> None:
        """Use the same state and telemetry providers as the API."""
        self.app = app
        self.health = health
        self.tracer = telemetry.tracer_provider.get_tracer(_SERVICE)
        meter = telemetry.meter_provider.get_meter(_SERVICE)
        self.active = meter.create_up_down_counter("classifier.grpc.active")
        self.duration = meter.create_histogram("rpc.server.call.duration", unit="s")

    @asynccontextmanager
    async def _call(self, method: str, context: aio.ServicerContext) -> AsyncIterator[None]:
        """Trace the whole RPC and return bounded errors without exposing request data."""
        carrier = {
            key: value
            for key, value in context.invocation_metadata() or ()
            if key == "traceparent" and isinstance(value, str)
        }
        parent = TraceContextTextMapPropagator().extract(carrier)
        labels = {"rpc.system": "grpc", "rpc.method": method, "rpc.service": _SERVICE}
        started = monotonic()
        self.active.add(1, labels)
        with self.tracer.start_as_current_span(
            f"{_SERVICE}/{method}",
            context=parent,
            kind=SpanKind.SERVER,
            attributes=labels,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            code = StatusCode.OK
            try:
                await _authenticate(context)
                yield
            except aio.AbortError:
                code = context.code() or StatusCode.UNKNOWN
                raise
            except asyncio.CancelledError:
                code = StatusCode.CANCELLED
                raise
            except HTTPException as error:
                code, detail = _FAILURES.get(error.status_code, _INTERNAL)
                await context.abort(code, detail)
            except Exception as error:
                code, detail = _INTERNAL
                # Retain stack locations without logging the original message or exception chain.
                logger.error(
                    "gRPC %s failed",
                    method,
                    exc_info=RuntimeError(detail).with_traceback(error.__traceback__),
                )
                await context.abort(code, detail)
            finally:
                span.set_attribute("rpc.grpc.status_code", code.value[0])
                if code != StatusCode.OK:
                    span.set_status(SpanStatus.ERROR)
                self.active.add(-1, labels)
                self.duration.record(monotonic() - started, {**labels, "rpc.status": code.name})

    @override
    async def GetHealth(
        self, request: messages.GetHealthRequest, context: aio.ServicerContext
    ) -> messages.GetHealthResponse:
        """Return the live runtime and model snapshot."""
        async with self._call("GetHealth", context):
            health = await self.health()
            return messages.GetHealthResponse(
                status=health.status,
                models_loaded=health.models_loaded,
                current_model=health.current_model,
                websocket_connections=health.websocket_connections,
                compute_device=health.compute_device.value,
                gpu_count=health.gpu_count,
            )

    @override
    async def Predict(
        self, request: messages.PredictRequest, context: aio.ServicerContext
    ) -> messages.PredictResponse:
        """Return one classification without writing prediction history."""
        async with self._call("Predict", context):
            name = request.model_name if request.HasField("model_name") else None
            result, _, _ = await predict_bytes(self.app, request.image, name)
            return messages.PredictResponse(
                class_name=result.class_name,
                confidence=result.confidence,
                model_name=result.model_name,
                probabilities=result.probabilities,
            )

    @override
    async def GetDownloadStatus(
        self, request: messages.GetDownloadStatusRequest, context: aio.ServicerContext
    ) -> messages.GetDownloadStatusResponse:
        """Read the current download without allocating a stream subscription."""
        async with self._call("GetDownloadStatus", context):
            job = await get_download_status(request.job_id)
            return messages.GetDownloadStatusResponse(snapshot=_download_snapshot(job))

    @override
    async def GetTrainingStatus(
        self, request: messages.GetTrainingStatusRequest, context: aio.ServicerContext
    ) -> messages.GetTrainingStatusResponse:
        """Read the same training snapshot as the HTTP status endpoint."""
        async with self._call("GetTrainingStatus", context):
            job = await training.get_training_status(request.job_id)
            return messages.GetTrainingStatusResponse(snapshot=_training_snapshot(job))

    @override
    async def WatchTraining(
        self, request: messages.WatchTrainingRequest, context: aio.ServicerContext
    ) -> AsyncIterator[messages.WatchTrainingResponse]:
        """Relay training events until completion, failure or cancellation."""
        async with self._call("WatchTraining", context):
            seen = False
            async with aclosing(training.stream_training_events(request.job_id)) as events:
                async for event in events:
                    seen = True
                    yield messages.WatchTrainingResponse(snapshot=_training_snapshot(event))
            if not seen:
                await context.abort(StatusCode.NOT_FOUND, "Training job not found")

    @override
    async def WatchDownload(
        self, request: messages.WatchDownloadRequest, context: aio.ServicerContext
    ) -> AsyncIterator[messages.WatchDownloadResponse]:
        """Stream the current snapshot and changes until termination or cancellation."""
        async with self._call("WatchDownload", context):
            seen = False
            async with aclosing(stream_download_events(request.job_id)) as events:
                async for event in events:
                    seen = True
                    yield _download_snapshot(event)
            if not seen:
                await context.abort(StatusCode.NOT_FOUND, "Download not found")


@asynccontextmanager
async def grpc_listener(
    app: FastAPI, health: Health, telemetry: Telemetry
) -> AsyncIterator[int | None]:
    """Bind only a mutually authenticated TLS port, and drain it before shutdown."""
    address = grpc_address(os.environ)
    if address is None:
        yield None
        return
    directory = os.environ.get(_TLS_DIR, "").strip()
    if not directory:
        raise ValueError(f"{_TLS_DIR} is required for gRPC")
    tls = Path(directory)
    credentials = grpc.ssl_server_credentials(
        [((tls / "server.key").read_bytes(), (tls / "server.crt").read_bytes())],
        root_certificates=(tls / "client-ca.crt").read_bytes(),
        require_client_auth=True,
    )
    limit = max_upload_bytes(os.environ) + _ENVELOPE_BYTES
    server = aio.server(
        options=(("grpc.max_receive_message_length", limit), ("grpc.so_reuseport", 0))
    )
    services.add_ClassifierServiceServicer_to_server(
        ClassifierService(app, health, telemetry), server
    )
    port = server.add_secure_port(address, credentials)
    await server.start()
    try:
        yield port
    finally:
        await server.stop(_DRAIN_SECONDS)
