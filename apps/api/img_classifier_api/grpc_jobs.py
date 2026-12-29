"""Submit work through the HTTP job handlers without sending an HTTP request."""

import asyncio
from collections.abc import Awaitable, Callable

from classifier.v1 import classifier_pb2 as messages
from fastapi import BackgroundTasks, HTTPException
from google.protobuf.json_format import MessageToDict
from pydantic import BaseModel, ValidationError

from img_classifier_api.idempotency import IdempotencyStore, StoredResponse, reserve
from img_classifier_api.job_dispatch import WorkerTasks
from img_classifier_api.routers import datasets, training

_DOWNLOAD_PATH = "/api/v1/datasets/download/url"
_TRAINING_PATH = "/api/v1/training/start"


async def _submit[Body: BaseModel, Receipt: BaseModel](
    workers: asyncio.TaskGroup,
    store: IdempotencyStore,
    path: str,
    key: str | None,
    body: Body,
    enqueue: Callable[[Body, BackgroundTasks], Awaitable[Receipt]],
    receipt: type[Receipt],
) -> tuple[Receipt, bool]:
    """Share HTTP key slots and let accepted work outlive the caller's connection."""
    reservation = None
    if key is not None:
        payload = body.model_dump_json(exclude_unset=True).encode()
        reservation = reserve(store, ("POST", path, key), payload)
        if isinstance(reservation, StoredResponse):
            return receipt.model_validate_json(reservation.body), True

    try:
        tasks = WorkerTasks()
        result = await enqueue(body, tasks)
        workers.create_task(tasks())
        for register in tasks.registrations:
            register()
        if reservation is not None:
            reservation.complete(
                StoredResponse(200, result.model_dump_json().encode(), "application/json")
            )
        return result, False
    finally:
        if reservation is not None:
            reservation.release()


async def start_download(
    workers: asyncio.TaskGroup, store: IdempotencyStore, request: messages.StartDownloadRequest
) -> messages.StartDownloadResponse:
    """Preserve optional download fields and keep credentials out of the receipt."""
    if not request.url:
        raise HTTPException(400)
    # Protobuf JSON omits unset optionals, so HTTP defaults still apply.
    body = datasets.DownloadUrlRequest.model_validate(MessageToDict(request))
    key = request.idempotency_key if request.HasField("idempotency_key") else None
    result, replayed = await _submit(
        workers,
        store,
        _DOWNLOAD_PATH,
        key,
        body,
        datasets.download_dataset_from_url,
        datasets.DownloadJobResponse,
    )
    return messages.StartDownloadResponse(
        job_id=result.job_id,
        status=result.status.value,
        message=result.message,
        created_at=result.created_at.isoformat(),
        replayed=replayed,
    )


async def start_training(
    workers: asyncio.TaskGroup, store: IdempotencyStore, request: messages.StartTrainingRequest
) -> messages.StartTrainingResponse:
    """Validate supplied settings against the HTTP schema before reserving a job."""
    try:
        body = training.TrainingJobRequest.model_validate(
            MessageToDict(request, preserving_proto_field_name=True)
        )
    except ValidationError:
        raise HTTPException(400) from None
    key = request.idempotency_key if request.HasField("idempotency_key") else None
    result, replayed = await _submit(
        workers,
        store,
        _TRAINING_PATH,
        key,
        body,
        training.start_training_job,
        training.TrainingJobResponse,
    )
    return messages.StartTrainingResponse(
        job_id=result.job_id,
        status=result.status.value,
        message=result.message,
        created_at=result.created_at.isoformat(),
        replayed=replayed,
    )


async def cancel_training(job_id: str) -> messages.CancelTrainingResponse:
    """Publish the shared terminal event and remove the job from the registry."""
    result = await training.cancel_training_job(job_id)
    return messages.CancelTrainingResponse(message=result.message)
