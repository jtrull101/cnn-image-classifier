"""Router for dataset management and download endpoints.

Supports downloading datasets from:
- Any direct URL (GitHub release assets, etc.)
- Kaggle via the Kaggle REST API (credentials read from OpenBao)

Downloaded archives (ZIP) are automatically extracted.
"""

import asyncio
import base64
import logging
import re
import shutil
import uuid
import zipfile
from collections.abc import AsyncGenerator
from contextlib import aclosing
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, ConfigDict, Field

from img_classifier_api.dataset_paths import confine, deletion_target
from img_classifier_api.dataset_paths import datasets_dir as _datasets_dir
from img_classifier_api.idempotency import IDEMPOTENCY_RESPONSES, idempotency
from img_classifier_api.job_events import JobEventHub, stream_job_events
from img_classifier_api.job_store import JobStore
from img_classifier_api.openbao import (
    KaggleCredentials,
    SecretStoreError,
    fetch_kaggle_credentials,
)
from img_classifier_api.pagination import (
    DEFAULT_PAGE_SIZE,
    InvalidCursorError,
    PageCursor,
    PageLimit,
    PageSkip,
    page_by_name,
)
from img_classifier_api.problem import ProblemError
from img_classifier_api.safe_download import DownloadRefused, download, parse_download_url
from img_classifier_api.safe_extract import ExtractionLimits, extract_zip
from img_classifier_api.schemas import MessageResponse, error_response
from img_classifier_api.timestamps import UtcDatetime

logger = logging.getLogger(__name__)

_KAGGLE_DATASET = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")

_DOWNLOAD_FAILED = "Download failed"

router = APIRouter()


class DownloadJobStatus(StrEnum):
    """Download job status values."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _safe_dataset_path(datasets_dir: Path, dataset_name: str) -> Path:
    """Resolve dataset path and verify it is inside datasets_dir (path traversal guard)."""
    candidate = confine(datasets_dir, dataset_name)
    if candidate is None:
        raise HTTPException(400, "Invalid dataset name")
    return candidate


def _url_filename(url: str) -> str:
    """The last segment of the download URL, used as the local file name."""
    return url.rstrip("/").split("/")[-1]


def _download_file(url: str, destination: Path, headers: dict[str, str]) -> None:
    """Download a file from a public HTTPS *url* to *destination* (run in a thread)."""
    download(url, destination, headers)


def _failure_message(exc: Exception) -> str:
    """What a failed job tells the client: a refusal's own message, otherwise a fixed one."""
    return str(exc) if isinstance(exc, DownloadRefused) else _DOWNLOAD_FAILED


def _unpack_download(zip_path: Path, extract_to: Path) -> None:
    """Unpack a downloaded ZIP within the limits and remove it, also when that fails."""
    try:
        extract_zip(zip_path, extract_to, ExtractionLimits.from_environment())
    finally:
        zip_path.unlink()


def _dataset_name_from_url(url: str, override: str | None) -> str:
    """Derive a dataset directory name from the download URL or user override."""
    if override:
        return override
    filename = url.rstrip("/").split("/")[-1]
    # Strip common archive extensions to form a clean folder name
    for ext in (".zip", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz"):
        if filename.lower().endswith(ext):
            return filename[: -len(ext)]
    return filename


def _list_datasets_sync(datasets_dir: Path) -> list["DatasetSummary"]:
    """Enumerate datasets directory (blocking I/O, run in a thread)."""
    summaries: list[DatasetSummary] = []
    if datasets_dir.exists():
        for entry in sorted(datasets_dir.iterdir()):
            if entry.is_dir():
                num_items = sum(1 for _ in entry.iterdir())
                summaries.append(
                    DatasetSummary(name=entry.name, path=str(entry), num_items=num_items)
                )
    return summaries


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------


class DatasetSummary(BaseModel):
    """Summary of a single local dataset."""

    name: str
    path: str
    num_items: int = Field(
        ..., description="Number of top-level items (files + dirs) in the dataset"
    )


class ListDatasetsResponse(BaseModel):
    """Response listing available local datasets."""

    datasets: list[DatasetSummary]
    datasets_dir: str
    total: int = Field(..., description="Number of datasets in all pages")
    next_cursor: str | None = Field(
        None, description="Pass as `cursor` to get the next page; null on the last page"
    )


class DownloadUrlRequest(BaseModel):
    """Request to download a dataset from an arbitrary URL."""

    url: str = Field(..., description="Download URL (GitHub release asset, direct link, etc.)")
    name: str | None = Field(
        None, description="Dataset name (defaults to filename without extension)"
    )
    extract: bool = Field(True, description="Extract ZIP archives after download")
    authorization: str | None = Field(
        None, description="Value for the Authorization header (e.g. 'Bearer TOKEN')"
    )


class KaggleDownloadRequest(BaseModel):
    """Request to download a dataset from Kaggle; credentials come from OpenBao, not the client."""

    dataset: str = Field(
        ..., description="Kaggle dataset identifier in the form 'owner/dataset-name'"
    )
    name: str | None = Field(None, description="Dataset name (defaults to Kaggle dataset slug)")
    extract: bool = Field(True, description="Extract the downloaded ZIP archive")


class DownloadJobResponse(BaseModel):
    """Response after queuing a download job."""

    job_id: str
    status: DownloadJobStatus
    message: str
    created_at: UtcDatetime


class DownloadStatusResponse(BaseModel):
    """Full status of a download job."""

    # Frozen: the job store holds one record per job and replaces it on every change.
    model_config = ConfigDict(frozen=True)

    job_id: str
    status: DownloadJobStatus
    message: str | None
    dataset_name: str | None
    dataset_path: str | None
    error: str | None
    created_at: UtcDatetime
    completed_at: UtcDatetime | None


# In-memory storage for download jobs (lost on server restart, same pattern as training jobs).
download_jobs: JobStore[DownloadStatusResponse] = JobStore()

# Open event streams, woken whenever a download job's status changes.
download_events: JobEventHub[DownloadStatusResponse] = JobEventHub()

_TERMINAL_STATUSES = frozenset({DownloadJobStatus.COMPLETED, DownloadJobStatus.FAILED})


def publish_download_status(job_id: str) -> None:
    """Send the job's current status to every open event stream; a removed job sends nothing."""
    job = download_jobs.get(job_id)
    if job is not None:
        download_events.publish(job_id, job)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/datasets",
    response_model=ListDatasetsResponse,
    responses={400: error_response("The cursor is not valid, or is combined with skip")},
)
async def list_datasets(
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    skip: PageSkip = 0,
    cursor: PageCursor = None,
) -> ListDatasetsResponse:
    """List datasets in the local datasets directory by name, a page at a time."""
    datasets_dir = _datasets_dir()
    summaries = await asyncio.to_thread(_list_datasets_sync, datasets_dir)
    try:
        page, next_cursor = page_by_name(summaries, lambda s: s.name, limit, cursor, skip)
    except InvalidCursorError as error:
        raise HTTPException(400, str(error)) from None
    return ListDatasetsResponse(
        datasets=list(page),
        datasets_dir=str(datasets_dir),
        total=len(summaries),
        next_cursor=next_cursor,
    )


@router.post(
    "/datasets/download/url",
    response_model=DownloadJobResponse,
    dependencies=[Depends(idempotency)],
    responses=IDEMPOTENCY_RESPONSES,
)
async def download_dataset_from_url(
    request: DownloadUrlRequest,
    background_tasks: BackgroundTasks,
) -> DownloadJobResponse:
    """Queue a dataset download from a public HTTPS URL.

    Supports GitHub release assets and any publicly accessible direct link.
    Pass an ``authorization`` value to handle authenticated endpoints
    (e.g. ``'Bearer <token>'``).  ZIP archives are extracted automatically
    when *extract* is ``true``.
    """
    try:
        parse_download_url(request.url)
    except DownloadRefused as error:
        raise HTTPException(400, str(error)) from None
    datasets_dir = _datasets_dir()
    _safe_dataset_path(datasets_dir, _url_filename(request.url))
    _safe_dataset_path(datasets_dir, _dataset_name_from_url(request.url, request.name))

    job_id = str(uuid.uuid4())
    created_at = datetime.now(UTC)
    download_jobs.add(
        job_id,
        DownloadStatusResponse(
            job_id=job_id,
            status=DownloadJobStatus.QUEUED,
            message="Download queued",
            dataset_name=None,
            dataset_path=None,
            error=None,
            created_at=created_at,
            completed_at=None,
        ),
    )
    background_tasks.add_task(_run_url_download, job_id, request)
    return DownloadJobResponse(
        job_id=job_id,
        status=DownloadJobStatus.QUEUED,
        message="Dataset download queued",
        created_at=created_at,
    )


@router.post(
    "/datasets/download/kaggle",
    response_model=DownloadJobResponse,
    dependencies=[Depends(idempotency)],
    responses={
        **IDEMPOTENCY_RESPONSES,
        503: error_response("OpenBao credentials unavailable; the `code` member says why"),
    },
)
async def download_dataset_from_kaggle(
    request: KaggleDownloadRequest,
    background_tasks: BackgroundTasks,
) -> DownloadJobResponse:
    """Queue a dataset download from Kaggle using the Kaggle REST API.

    The Kaggle username and key are read from OpenBao when the request arrives, so a missing or
    unreachable secret store fails here with 503 instead of in the background. They authenticate
    with Basic auth against
    ``https://www.kaggle.com/api/v1/datasets/download/<owner>/<dataset>``.
    """
    if not _KAGGLE_DATASET.fullmatch(request.dataset):
        raise HTTPException(400, "dataset must be in the format 'owner/dataset-name'")
    slug = request.dataset.split("/", 1)[1]
    datasets_dir = _datasets_dir()
    _safe_dataset_path(datasets_dir, slug)
    _safe_dataset_path(datasets_dir, request.name or slug)
    try:
        credentials = await fetch_kaggle_credentials()
    except SecretStoreError as error:
        raise ProblemError(503, error.message, code=error.code) from None

    job_id = str(uuid.uuid4())
    created_at = datetime.now(UTC)
    download_jobs.add(
        job_id,
        DownloadStatusResponse(
            job_id=job_id,
            status=DownloadJobStatus.QUEUED,
            message="Kaggle download queued",
            dataset_name=None,
            dataset_path=None,
            error=None,
            created_at=created_at,
            completed_at=None,
        ),
    )
    background_tasks.add_task(_run_kaggle_download, job_id, request, credentials)
    return DownloadJobResponse(
        job_id=job_id,
        status=DownloadJobStatus.QUEUED,
        message="Kaggle dataset download queued",
        created_at=created_at,
    )


@router.get(
    "/datasets/download/{job_id}",
    response_model=DownloadStatusResponse,
    responses={404: error_response("Unknown download job")},
)
async def get_download_status(job_id: str) -> DownloadStatusResponse:
    """Get the status of a dataset download job."""
    job = download_jobs.get(job_id)
    if job is None:
        raise HTTPException(404, f"Download job not found: {job_id}")

    return job


def _require_download_job(job_id: str) -> str:
    """Dependency: the job id, or a 404 before any stream starts."""
    if job_id not in download_jobs:
        raise HTTPException(404, f"Download job not found: {job_id}")
    return job_id


@router.get(
    "/datasets/download/{job_id}/events",
    response_class=EventSourceResponse,
    responses={
        404: error_response("Unknown download job"),
    },
)
async def stream_download_events(
    job_id: str = Depends(_require_download_job),
) -> AsyncGenerator[DownloadStatusResponse]:
    """
    Stream a dataset download job's status as Server-Sent Events.

    The first event is the job's current status, each later event is a change, and the stream
    ends after a terminal one (completed or failed). Every event is a ``DownloadStatusResponse``.
    Use GET /datasets/download/{job_id} for a single read.
    """

    def snapshot() -> DownloadStatusResponse | None:
        return download_jobs.get(job_id)

    def is_terminal(event: DownloadStatusResponse) -> bool:
        return event.status in _TERMINAL_STATUSES

    # Release the subscription immediately when either transport closes the outer stream.
    async with aclosing(
        stream_job_events(download_events, job_id, snapshot, is_terminal)
    ) as events:
        async for event in events:
            yield event


@router.delete("/datasets/{dataset_name}", response_model=MessageResponse)
async def delete_dataset(dataset_name: str) -> MessageResponse:
    """Delete a local dataset directory."""
    datasets_dir = _datasets_dir()
    dataset_path = deletion_target(datasets_dir, dataset_name)
    if dataset_path is None:
        raise HTTPException(400, "Invalid dataset name")

    if not dataset_path.exists():
        raise HTTPException(404, f"Dataset not found: {dataset_name}")
    if not dataset_path.is_dir():
        raise HTTPException(400, f"Not a dataset directory: {dataset_name}")

    await asyncio.to_thread(shutil.rmtree, dataset_path)
    return MessageResponse(message=f"Dataset '{dataset_name}' deleted successfully")


# ---------------------------------------------------------------------------
# Background tasks
# ---------------------------------------------------------------------------


async def _run_url_download(job_id: str, request: DownloadUrlRequest) -> None:
    """Background task: download a dataset from an arbitrary URL."""
    try:
        download_jobs.update(job_id, status=DownloadJobStatus.RUNNING, message="Downloading…")
        publish_download_status(job_id)

        datasets_dir = _datasets_dir()
        datasets_dir.mkdir(parents=True, exist_ok=True)

        headers: dict[str, str] = {}
        if request.authorization:
            headers["Authorization"] = request.authorization

        url_filename = _url_filename(request.url)
        dataset_name = _dataset_name_from_url(request.url, request.name)
        download_path = datasets_dir / url_filename

        await asyncio.to_thread(_download_file, request.url, download_path, headers)

        if request.extract and zipfile.is_zipfile(download_path):
            extract_dir = datasets_dir / dataset_name
            await asyncio.to_thread(_unpack_download, download_path, extract_dir)
            final_path = extract_dir
        else:
            final_path = download_path

        download_jobs.update(
            job_id,
            status=DownloadJobStatus.COMPLETED,
            message="Download completed successfully",
            dataset_name=dataset_name,
            dataset_path=str(final_path),
            completed_at=datetime.now(UTC),
        )
        publish_download_status(job_id)

    except Exception as exc:
        logger.exception("URL download job %s failed", job_id)
        download_jobs.update(
            job_id,
            status=DownloadJobStatus.FAILED,
            message=None,
            error=_failure_message(exc),
            completed_at=datetime.now(UTC),
        )
        publish_download_status(job_id)


async def _run_kaggle_download(
    job_id: str, request: KaggleDownloadRequest, credentials: KaggleCredentials
) -> None:
    """Background task: download a dataset from Kaggle."""
    try:
        download_jobs.update(
            job_id, status=DownloadJobStatus.RUNNING, message="Downloading from Kaggle…"
        )
        publish_download_status(job_id)

        datasets_dir = _datasets_dir()
        datasets_dir.mkdir(parents=True, exist_ok=True)

        owner, slug = request.dataset.split("/", 1)
        dataset_name = request.name or slug
        url = f"https://www.kaggle.com/api/v1/datasets/download/{owner}/{slug}"

        pair = f"{credentials.username}:{credentials.key}"
        encoded = base64.b64encode(pair.encode()).decode()
        headers = {"Authorization": f"Basic {encoded}"}

        zip_filename = f"{slug}.zip"
        download_path = datasets_dir / zip_filename

        await asyncio.to_thread(_download_file, url, download_path, headers)

        if request.extract and zipfile.is_zipfile(download_path):
            extract_dir = datasets_dir / dataset_name
            await asyncio.to_thread(_unpack_download, download_path, extract_dir)
            final_path = extract_dir
        else:
            final_path = download_path

        download_jobs.update(
            job_id,
            status=DownloadJobStatus.COMPLETED,
            message="Kaggle download completed successfully",
            dataset_name=dataset_name,
            dataset_path=str(final_path),
            completed_at=datetime.now(UTC),
        )
        publish_download_status(job_id)

    except Exception as exc:
        logger.exception("Kaggle download job %s failed", job_id)
        download_jobs.update(
            job_id,
            status=DownloadJobStatus.FAILED,
            message=None,
            error=_failure_message(exc),
            completed_at=datetime.now(UTC),
        )
        publish_download_status(job_id)
