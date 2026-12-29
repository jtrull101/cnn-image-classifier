"""Router for dataset management and download endpoints.

Supports downloading datasets from:
- Any direct URL (GitHub release assets, etc.)
- Kaggle via the Kaggle REST API (credentials read from OpenBao)

Downloaded archives (ZIP) are automatically extracted.
"""

import asyncio
import base64
import ctypes
import logging
import os
import re
import shutil
import sys
import uuid
import zipfile
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, ConfigDict, Field

from img_classifier_api.dataset_inventory import ListDatasetsResponse, dataset_page
from img_classifier_api.dataset_paths import confine, deletion_target
from img_classifier_api.dataset_paths import datasets_dir as _datasets_dir
from img_classifier_api.idempotency import IDEMPOTENCY_RESPONSES, idempotency
from img_classifier_api.job_dispatch import stage_job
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
)
from img_classifier_api.problem import ProblemError
from img_classifier_api.safe_download import DownloadRefused, download, parse_download_url
from img_classifier_api.safe_extract import ExtractionLimits, extract_zip
from img_classifier_api.schemas import MessageResponse, error_response
from img_classifier_api.timestamps import UtcDatetime

logger = logging.getLogger(__name__)

_KAGGLE_DATASET = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")

_DOWNLOAD_FAILED = "Download failed"
_AT_FDCWD = -100
_RENAME_NOREPLACE = 1
_RENAME_EXCL = 4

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
    """Use the validated URL's final path segment or host, never query or fragment."""
    parsed = urlsplit(url)
    return parsed.path.rstrip("/").split("/")[-1] or parsed.netloc


def _download_file(url: str, destination: Path, headers: dict[str, str]) -> None:
    """Download a file from a public HTTPS *url* to *destination* (run in a thread)."""
    download(url, destination, headers)


def _download_traceback(exc: Exception) -> RuntimeError:
    """Keep the failure type and frames without the signed redirect URL or cause chain."""
    return RuntimeError(type(exc).__name__).with_traceback(exc.__traceback__)


def _failure_message(exc: Exception) -> str:
    """What a failed job tells the client: a refusal's own message, otherwise a fixed one."""
    return str(exc) if isinstance(exc, DownloadRefused) else _DOWNLOAD_FAILED


def _publish_directory(staged: Path, destination: Path) -> None:
    """Rename a complete dataset without replacing even an empty competing directory."""
    if sys.platform == "win32":
        staged.rename(destination)
        return
    # POSIX rename alone can replace an empty directory between an existence check and rename.
    libc = ctypes.CDLL(None, use_errno=True)
    source, target = os.fsencode(staged), os.fsencode(destination)
    if sys.platform == "darwin":
        result = libc.renamex_np(source, target, _RENAME_EXCL)
    else:
        result = libc.renameat2(_AT_FDCWD, source, _AT_FDCWD, target, _RENAME_NOREPLACE)
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), destination)


def _cleanup_staging(cleanup: Callable[[], None]) -> None:
    """Report cleanup faults without replacing the outcome of the atomic publication."""
    try:
        cleanup()
    except OSError as error:
        logger.error("Dataset staging cleanup failed: %s", type(error).__name__)


def _publish_archive(archive: Path, destination: Path) -> None:
    """Extract outside the dataset inventory, then publish on the same volume."""
    private = TemporaryDirectory(dir=archive.parent.parent)
    try:
        staged = Path(private.name) / "contents"
        extract_zip(archive, staged, ExtractionLimits.from_environment(), exclusive=True)
        _publish_directory(staged, destination)
    finally:
        _cleanup_staging(private.cleanup)


def _publish_download(
    url: str, headers: dict[str, str], target: Path, extract_to: Path | None
) -> Path:
    """Stage on the target filesystem and never truncate or remove a competing job's data."""
    with NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
        staging = Path(temporary.name)
    try:
        _download_file(url, staging, headers)
        if extract_to is not None and zipfile.is_zipfile(staging):
            _publish_archive(staging, extract_to)
            return extract_to
        try:
            target.hardlink_to(staging)
        except FileExistsError:
            target = target.with_name(f"{uuid.uuid4().hex}-{target.name}")
            target.hardlink_to(staging)
        return target
    finally:
        _cleanup_staging(lambda: staging.unlink(missing_ok=True))


def _dataset_name_from_url(url: str, override: str | None) -> str:
    """Derive a dataset directory name from the download URL or user override."""
    if override:
        return override
    filename = _url_filename(url)
    # Strip common archive extensions to form a clean folder name
    for ext in (".zip", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz"):
        if filename.lower().endswith(ext):
            return filename[: -len(ext)]
    return filename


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
    try:
        return await asyncio.to_thread(dataset_page, datasets_dir, limit, cursor, skip)
    except InvalidCursorError as error:
        raise HTTPException(400, str(error)) from None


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
    stage_job(
        background_tasks,
        download_jobs,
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
    stage_job(
        background_tasks,
        download_jobs,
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
        final_path = await asyncio.to_thread(
            _publish_download,
            request.url,
            headers,
            datasets_dir / url_filename,
            datasets_dir / dataset_name if request.extract else None,
        )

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
        logger.exception("URL download job %s failed", job_id, exc_info=_download_traceback(exc))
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
        final_path = await asyncio.to_thread(
            _publish_download,
            url,
            headers,
            datasets_dir / zip_filename,
            datasets_dir / dataset_name if request.extract else None,
        )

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
        logger.exception("Kaggle download job %s failed", job_id, exc_info=_download_traceback(exc))
        download_jobs.update(
            job_id,
            status=DownloadJobStatus.FAILED,
            message=None,
            error=_failure_message(exc),
            completed_at=datetime.now(UTC),
        )
        publish_download_status(job_id)
