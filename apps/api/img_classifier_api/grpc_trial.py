"""Opt-in HealthScanAI transport sharing the HTTP application's models and jobs."""

import asyncio
import logging
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import AsyncExitStack, aclosing, asynccontextmanager
from functools import partial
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

from img_classifier_api.auth import load_oidc_settings, require_creator, require_user
from img_classifier_api.comparison import NO_MODELS, EncodedImage, compare_models
from img_classifier_api.grpc_jobs import cancel_training, start_download, start_training
from img_classifier_api.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from img_classifier_api.problem import ProblemError
from img_classifier_api.routers import datasets, models, training
from img_classifier_api.routers.datasets import (
    DownloadStatusResponse,
    get_download_status,
    list_datasets,
    stream_download_events,
)
from img_classifier_api.routers.predictions import predict_bytes
from img_classifier_api.schemas import HealthCheckResponse, PredictionResponse
from img_classifier_api.telemetry import Telemetry
from img_classifier_api.upload_limit import max_upload_bytes

logger = logging.getLogger(__name__)
_BEARER = re.compile(r"bearer (\S+)", re.IGNORECASE)
_ADDRESS = "IMG_CLASSIFIER_GRPC_ADDRESS"
_TLS_DIR = "IMG_CLASSIFIER_GRPC_TLS_DIR"
# Five 512-character selections can use 7,680 UTF-8 bytes before filename and framing.
_ENVELOPE_BYTES = 8192
_DRAIN_SECONDS = 5
_SERVICE = "classifier.v1.ClassifierService"
_FAILURES = {
    400: (StatusCode.INVALID_ARGUMENT, "Invalid image"),
    422: (StatusCode.INVALID_ARGUMENT, "Model name too long"),
    401: (StatusCode.UNAUTHENTICATED, "Invalid credentials"),
    403: (StatusCode.PERMISSION_DENIED, "Insufficient role"),
    404: (StatusCode.NOT_FOUND, "Resource not found"),
    413: (StatusCode.RESOURCE_EXHAUSTED, "Upload limit exceeded"),
    503: (StatusCode.UNAVAILABLE, "Identity provider unavailable"),
}
_KEY_FAILURES = {
    "idempotency_key_invalid": (StatusCode.INVALID_ARGUMENT, "Invalid idempotency key"),
    "idempotency_key_reused": (StatusCode.ALREADY_EXISTS, "Idempotency key reused"),
    "idempotency_request_in_progress": (StatusCode.ABORTED, "Request in progress"),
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


async def _authenticate(context: aio.ServicerContext, *, creator: bool) -> None:
    """Require bounded calls and apply the corresponding HTTP role policy."""
    if context.time_remaining() is None:
        await context.abort(StatusCode.INVALID_ARGUMENT, "Deadline required")
    token = bearer_token(context.invocation_metadata() or ())
    if token is None:
        await context.abort(StatusCode.UNAUTHENTICATED, "Bearer token required")
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    await asyncio.to_thread(require_creator if creator else require_user, credentials)


type ListRequest = (
    messages.ListModelsRequest | messages.ListDatasetsRequest | messages.ListTrainingJobsRequest
)


def _prediction(result: PredictionResponse) -> messages.PredictResponse:
    """Preserve the classifier scores for both prediction methods."""
    return messages.PredictResponse(
        class_name=result.class_name,
        confidence=result.confidence,
        model_name=result.model_name,
        probabilities=result.probabilities,
    )


async def _compare_predictions(
    app: FastAPI, request: messages.ComparePredictionsRequest
) -> messages.ComparePredictionsResponse:
    """Bound the request and map each unique model to its wire result."""
    image = request.image
    if (
        len(image) > max_upload_bytes(os.environ)
        or request.ByteSize() - len(image) > _ENVELOPE_BYTES
    ):
        raise HTTPException(413)
    names = request.model_names or None
    result = await compare_models(
        app, request.image_name, names, partial(predict_bytes, app, EncodedImage(image))
    )
    return messages.ComparePredictionsResponse(
        image_name=result.image_name,
        predictions={name: _prediction(value) for name, value in result.predictions.items()},
    )


def _page_limit(request: ListRequest, default: int) -> int:
    """Distinguish omitted limits from an explicit zero before accessing the store."""
    if not request.HasField("limit"):
        return default
    if not 1 <= request.limit <= MAX_PAGE_SIZE:
        raise HTTPException(400)
    return request.limit


def _cursor(request: ListRequest) -> str | None:
    """Pass explicitly empty cursors to the HTTP validator instead of restarting the list."""
    return request.cursor if request.HasField("cursor") else None


async def _dataset_info(path: str) -> messages.GetDatasetInfoResponse:
    """Read the same class counts, optional shape and recommendation as HTTP."""
    info = await training.get_dataset_info(training.DatasetInfoRequest(dataset_path=path))
    return messages.GetDatasetInfoResponse(
        dataset_path=info.dataset_path,
        has_train_test_split=info.has_train_test_split,
        num_classes=info.num_classes,
        class_names=info.class_names,
        total_images=info.total_images,
        class_distribution=info.class_distribution,
        sample_image_shape=info.sample_image_shape,
        recommended_complexity=info.recommended_complexity.value,
        is_balanced=info.is_balanced,
    )


async def _delete_dataset(name: str) -> messages.DeleteDatasetResponse:
    """Apply the shared direct-child guard and return the HTTP confirmation."""
    result = await datasets.delete_dataset(name)
    return messages.DeleteDatasetResponse(message=result.message)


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
    """Serve trial methods without a second model or HTTP client."""

    def __init__(self, app: FastAPI, health: Health, telemetry: Telemetry) -> None:
        """Use the same state and telemetry providers as the API."""
        self.app = app
        self.health = health
        self.workers = asyncio.TaskGroup()
        self.tracer = telemetry.tracer_provider.get_tracer(_SERVICE)
        meter = telemetry.meter_provider.get_meter(_SERVICE)
        self.active = meter.create_up_down_counter("classifier.grpc.active")
        self.duration = meter.create_histogram("rpc.server.call.duration", unit="s")

    @asynccontextmanager
    async def _call(
        self, method: str, context: aio.ServicerContext, *, creator: bool = False
    ) -> AsyncIterator[None]:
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
                await _authenticate(context, creator=creator)
                yield
            except aio.AbortError:
                code = context.code() or StatusCode.UNKNOWN
                raise
            except asyncio.CancelledError:
                code = StatusCode.CANCELLED
                raise
            except ProblemError as error:
                code, detail = _KEY_FAILURES.get(error.code, _INTERNAL)
                await context.abort(code, detail)
            except HTTPException as error:
                code, detail = _FAILURES.get(error.status_code, _INTERNAL)
                if error.status_code == 400 and method == "LoadModel":
                    detail = "Invalid model path or name"
                if error.status_code == 400 and method == "StartTraining":
                    detail = "Invalid training request"
                if error.status_code == 400 and method == "StartDownload":
                    detail = "Invalid download request"
                if error.status_code == 400 and method.startswith("List"):
                    detail = "Invalid page limit or cursor"
                if error.status_code == 400 and method == "ComparePredictions":
                    detail = NO_MODELS
                if error.status_code == 400 and method in {"GetDatasetInfo", "DeleteDataset"}:
                    detail = "Invalid dataset"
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
            return _prediction(result)

    @override
    async def ComparePredictions(
        self, request: messages.ComparePredictionsRequest, context: aio.ServicerContext
    ) -> messages.ComparePredictionsResponse:
        """Compare one upload without recording history or repeating duplicate models."""
        async with self._call("ComparePredictions", context):
            return await _compare_predictions(self.app, request)

    @override
    async def DiscoverModels(
        self, request: messages.DiscoverModelsRequest, context: aio.ServicerContext
    ) -> messages.DiscoverModelsResponse:
        """Scan model directories without blocking the RPC event loop."""
        async with self._call("DiscoverModels", context):
            found = await asyncio.to_thread(models.discover_model_files, self.app)
            return messages.DiscoverModelsResponse(model_files=found.model_files, count=found.count)

    @override
    async def LoadModel(
        self, request: messages.LoadModelRequest, context: aio.ServicerContext
    ) -> messages.LoadModelResponse:
        """Load an allowed model file with the optional caller-supplied alias."""
        async with self._call("LoadModel", context, creator=True):
            name = request.model_name if request.HasField("model_name") else None
            body = models.LoadModelRequest(model_path=request.model_path, model_name=name)
            result = await models.load_model_file(self.app, body)
            return messages.LoadModelResponse(model_name=result.model_name, message=result.message)

    @override
    async def ActivateModel(
        self, request: messages.ActivateModelRequest, context: aio.ServicerContext
    ) -> messages.ActivateModelResponse:
        """Make a loaded model active for both transports."""
        async with self._call("ActivateModel", context, creator=True):
            if not request.model_name.strip():
                await context.abort(StatusCode.INVALID_ARGUMENT, "Model name required")
            result = models.activate_loaded_model(self.app, request.model_name)
            return messages.ActivateModelResponse(message=result.message)

    @override
    async def UnloadModel(
        self, request: messages.UnloadModelRequest, context: aio.ServicerContext
    ) -> messages.UnloadModelResponse:
        """Remove a loaded model from memory while retaining its file."""
        async with self._call("UnloadModel", context, creator=True):
            if not request.model_name.strip():
                await context.abort(StatusCode.INVALID_ARGUMENT, "Model name required")
            result = models.unload_registered_model(self.app, request.model_name)
            return messages.UnloadModelResponse(message=result.message)

    @override
    async def ListModels(
        self, request: messages.ListModelsRequest, context: aio.ServicerContext
    ) -> messages.ListModelsResponse:
        """List loaded models with the active selection and HTTP-compatible continuation."""
        async with self._call("ListModels", context):
            page = models.model_page(
                self.app, _page_limit(request, DEFAULT_PAGE_SIZE), _cursor(request)
            )
            return messages.ListModelsResponse(
                models=[
                    messages.ModelInfo(
                        name=item.name,
                        path=item.path,
                        num_classes=item.num_classes,
                        class_names=item.class_names,
                        input_shape=item.input_shape,
                        accuracy=item.accuracy,
                    )
                    for item in page.models
                ],
                current_model=page.current_model,
                total=page.total,
                next_cursor=page.next_cursor,
            )

    @override
    async def ListDatasets(
        self, request: messages.ListDatasetsRequest, context: aio.ServicerContext
    ) -> messages.ListDatasetsResponse:
        """Return dataset paths and item counts from the shared filesystem inventory."""
        async with self._call("ListDatasets", context):
            page = await list_datasets(
                limit=_page_limit(request, DEFAULT_PAGE_SIZE), cursor=_cursor(request)
            )
            return messages.ListDatasetsResponse(
                datasets=[
                    messages.DatasetSummary(
                        name=item.name, path=item.path, num_items=item.num_items
                    )
                    for item in page.datasets
                ],
                datasets_dir=page.datasets_dir,
                total=page.total,
                next_cursor=page.next_cursor,
            )

    @override
    async def GetDatasetInfo(
        self, request: messages.GetDatasetInfoRequest, context: aio.ServicerContext
    ) -> messages.GetDatasetInfoResponse:
        """Require the same creator token as the HTTP inspection endpoint."""
        async with self._call("GetDatasetInfo", context, creator=True):
            return await _dataset_info(request.dataset_path)

    @override
    async def DeleteDataset(
        self, request: messages.DeleteDatasetRequest, context: aio.ServicerContext
    ) -> messages.DeleteDatasetResponse:
        """Remove a named dataset after creator authorization."""
        async with self._call("DeleteDataset", context, creator=True):
            return await _delete_dataset(request.dataset_name)

    @override
    async def ListTrainingJobs(
        self, request: messages.ListTrainingJobsRequest, context: aio.ServicerContext
    ) -> messages.ListTrainingJobsResponse:
        """List jobs newest first with the HTTP timestamp and job ID tie-breaker."""
        async with self._call("ListTrainingJobs", context):
            page = await training.list_training_jobs(
                limit=_page_limit(request, training.DEFAULT_JOBS_PAGE), cursor=_cursor(request)
            )
            return messages.ListTrainingJobsResponse(
                jobs=[_training_snapshot(job) for job in page.jobs],
                total=page.total,
                next_cursor=page.next_cursor,
            )

    @override
    async def StartDownload(
        self, request: messages.StartDownloadRequest, context: aio.ServicerContext
    ) -> messages.StartDownloadResponse:
        """Queue a safe URL download or replay its original receipt after authorization."""
        async with self._call("StartDownload", context, creator=True):
            return await start_download(self.workers, self.app.state.idempotency, request)

    @override
    async def GetDownloadStatus(
        self, request: messages.GetDownloadStatusRequest, context: aio.ServicerContext
    ) -> messages.GetDownloadStatusResponse:
        """Read the current download without allocating a stream subscription."""
        async with self._call("GetDownloadStatus", context):
            job = await get_download_status(request.job_id)
            return messages.GetDownloadStatusResponse(snapshot=_download_snapshot(job))

    @override
    async def StartTraining(
        self, request: messages.StartTrainingRequest, context: aio.ServicerContext
    ) -> messages.StartTrainingResponse:
        """Queue training with the HTTP creator policy, validation and key store."""
        async with self._call("StartTraining", context, creator=True):
            return await start_training(self.workers, self.app.state.idempotency, request)

    @override
    async def CancelTraining(
        self, request: messages.CancelTrainingRequest, context: aio.ServicerContext
    ) -> messages.CancelTrainingResponse:
        """End job tracking without interrupting an active TensorFlow thread."""
        async with self._call("CancelTraining", context, creator=True):
            return await cancel_training(request.job_id)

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


async def _start_listener(server: aio.Server, drains: AsyncExitStack) -> None:
    """Register cleanup before starting because the secure socket is already bound."""
    drains.push_async_callback(server.stop, _DRAIN_SECONDS)
    await server.start()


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
    service = ClassifierService(app, health, telemetry)
    services.add_ClassifierServiceServicer_to_server(service, server)
    port = server.add_secure_port(address, credentials)
    # Stop admission before draining accepted jobs, even on exceptional lifespan exit.
    drains = AsyncExitStack()
    await drains.enter_async_context(service.workers)
    try:
        await _start_listener(server, drains)
        yield port
    finally:
        await drains.aclose()
