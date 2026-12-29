"""Router for training endpoints."""

import asyncio
import logging
import os
import uuid
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import aclosing
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.sse import EventSourceResponse
from img_classifier_config import ArchitectureComplexity, DatasetDetector
from img_classifier_training import HyperparameterSpace, OptimizerType, TrainingOrchestrator
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from img_classifier_api.dataset_paths import confine, datasets_dir, validate_project_name
from img_classifier_api.idempotency import IDEMPOTENCY_RESPONSES, idempotency
from img_classifier_api.job_dispatch import stage_job
from img_classifier_api.job_events import JobEventHub, stream_job_events
from img_classifier_api.job_store import JobStore
from img_classifier_api.pagination import (
    MAX_PAGE_SIZE,
    InvalidCursorError,
    decode_page_cursor,
    encode_cursor,
)
from img_classifier_api.schemas import MessageResponse, error_response
from img_classifier_api.timestamps import UtcDatetime

logger = logging.getLogger(__name__)


class JobStatus(StrEnum):
    """Training job status values."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _training_working_dir() -> Path:
    """Return the working directory for training artefacts.

    Respects ``IMG_CLASSIFIER_WORKING_DIR`` env var; defaults to a user-local
    directory rather than the world-readable ``/tmp``.
    """
    env_dir = os.environ.get("IMG_CLASSIFIER_WORKING_DIR", "").strip()
    if env_dir:
        return Path(env_dir) / "training"
    return Path.home() / ".local" / "share" / "img_classifier" / "training"


class DatasetInfoRequest(BaseModel):
    """Request to get dataset information."""

    dataset_path: str = Field(..., description="Path to dataset directory")


class DatasetInfoResponse(BaseModel):
    """Response with dataset information."""

    dataset_path: str
    has_train_test_split: bool
    num_classes: int
    class_names: list[str]
    total_images: int
    class_distribution: dict[str, int]
    sample_image_shape: tuple | None
    recommended_complexity: ArchitectureComplexity
    is_balanced: bool


class TrainingJobRequest(BaseModel):
    """Request to start a training job."""

    # Required
    dataset_path: str = Field(..., description="Path to dataset directory")
    project_name: Annotated[str, AfterValidator(validate_project_name)] = Field(
        ..., description="Name for this training project"
    )

    # Basic parameters
    num_epochs: int = Field(25, ge=1, le=200, description="Number of training epochs")
    batch_size: int = Field(32, ge=1, le=256, description="Batch size")
    learning_rate: float = Field(0.001, gt=0, le=1, description="Learning rate")
    architecture_complexity: ArchitectureComplexity = Field(
        ArchitectureComplexity.AUTO, description="Model complexity: auto, simple, medium, deep"
    )

    # Advanced parameters
    dropout_rate: float = Field(0.3, ge=0, lt=1, description="Dropout rate")
    validation_split: float = Field(0.2, gt=0, lt=1, description="Validation split ratio")
    test_split: float = Field(0.5, gt=0, lt=1, description="Test split ratio")
    data_percent: float = Field(1.0, gt=0, le=1, description="Percentage of data to use")

    # Callbacks
    use_early_stopping: bool = Field(True, description="Enable early stopping")
    early_stopping_patience: int = Field(20, ge=1, le=100, description="Early stopping patience")
    use_model_checkpoint: bool = Field(True, description="Save best model checkpoints")
    min_accuracy_to_save: float = Field(0.98, ge=0, le=1, description="Minimum accuracy to save")

    # Hyperparameter optimization
    optimize_hyperparameters: bool = Field(False, description="Enable hyperparameter optimization")
    optimizer_type: OptimizerType = Field(
        OptimizerType.RANDOM, description="Optimizer type: random, grid, bayesian"
    )
    max_trials: int = Field(20, ge=1, le=100, description="Maximum optimization trials")
    search_space_type: Literal["quick", "default", "full"] = Field(
        "default", description="Search space: quick, default, full"
    )


class TrainingJobResponse(BaseModel):
    """Response after starting a training job."""

    job_id: str
    status: JobStatus
    message: str
    created_at: UtcDatetime


class TrainingMetrics(BaseModel):
    """Scores of the epoch a running job has reached, as Keras reports them.

    Every score is None when the trainer has not reported it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    epoch: int | None = None
    loss: float | None = None
    accuracy: float | None = None
    val_loss: float | None = None
    val_accuracy: float | None = None


class TrainingResults(BaseModel):
    """Scores and saved model of a finished job.

    ``accuracy`` and ``loss`` repeat the test-set scores. A score the trainer did not report is
    None, never 0.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    accuracy: float | None = None
    loss: float | None = None
    train_accuracy: float | None = None
    train_loss: float | None = None
    val_accuracy: float | None = None
    val_loss: float | None = None
    test_accuracy: float | None = None
    test_loss: float | None = None
    model_path: str | None = None


class TrainingStatusResponse(BaseModel):
    """Response with training job status."""

    # Frozen: the job store holds one record per job and replaces it on every change.
    model_config = ConfigDict(frozen=True)

    job_id: str
    status: JobStatus
    progress: float  # 0-100
    current_epoch: int | None
    total_epochs: int | None
    current_metrics: TrainingMetrics | None
    final_results: TrainingResults | None
    error: str | None
    created_at: UtcDatetime
    started_at: UtcDatetime | None
    completed_at: UtcDatetime | None


class TrainingJobsListResponse(BaseModel):
    """Response with list of training jobs."""

    jobs: list[TrainingStatusResponse]
    total: int
    next_cursor: str | None = Field(
        None, description="Pass as `cursor` to get the next page; null on the last page"
    )


router = APIRouter()

# In-memory storage for training jobs.
# Known limitation: all job status is lost on server restart.
# Future improvement: persist to the SQLite database used by the predictions router.
training_jobs: JobStore[TrainingStatusResponse] = JobStore()

# Open event streams, woken whenever a job's status changes.
training_events: JobEventHub[TrainingStatusResponse] = JobEventHub()

DEFAULT_JOBS_PAGE = 50
_BAD_CURSOR = "cursor is not valid"
_CURSOR_PARTS = 2  # creation time and job id


def _job_position(job: TrainingStatusResponse) -> tuple[datetime, str]:
    """Where a job sits in the newest-first order: creation time, with the id breaking ties."""
    return (job.created_at, job.job_id)


def _jobs_cursor(last: TrainingStatusResponse) -> str:
    """The cursor that continues after ``last``."""
    return encode_cursor(last.created_at.isoformat(), last.job_id)


def _position_after(cursor: str | None, skip: int) -> tuple[datetime, str] | None:
    """The position a cursor points after, or a 400 for a cursor that is not usable."""
    try:
        parts = decode_page_cursor(cursor, skip, _CURSOR_PARTS)
    except InvalidCursorError as error:
        raise HTTPException(400, str(error)) from None
    if parts is None:
        return None
    try:
        created = datetime.fromisoformat(parts[0])
    except ValueError:
        raise HTTPException(400, _BAD_CURSOR) from None
    if created.tzinfo is None:
        raise HTTPException(400, _BAD_CURSOR)
    return created, parts[1]


_TERMINAL_STATUSES = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})
# A running job is never reported as 100 % until it has completed.
_RUNNING_PROGRESS_CAP = 99.0
_PERCENT = 100.0


def publish_training_status(job_id: str) -> None:
    """Send the job's current status to every open event stream; a removed job sends nothing."""
    job = training_jobs.get(job_id)
    if job is not None:
        training_events.publish(job_id, job)


def record_epoch(job_id: str, epoch_index: int, logs: Mapping[str, float]) -> None:
    """Record the scores of a finished epoch (0-based, as Keras counts) and announce them."""
    job = training_jobs.get(job_id)
    if job is None:
        return
    current = epoch_index + 1
    total = job.total_epochs
    progress = min(current / total * _PERCENT, _RUNNING_PROGRESS_CAP) if total else job.progress
    training_jobs.update(
        job_id,
        current_epoch=current,
        progress=progress,
        current_metrics=TrainingMetrics(
            epoch=current,
            loss=logs.get("loss"),
            accuracy=logs.get("accuracy"),
            val_loss=logs.get("val_loss"),
            val_accuracy=logs.get("val_accuracy"),
        ),
    )
    publish_training_status(job_id)


def _confined_dataset_path(value: str) -> Path:
    """The resolved dataset path, or a 403 when it is not inside the datasets directory."""
    path = confine(datasets_dir(), value)
    if path is None:
        raise HTTPException(403, "dataset_path must be inside the datasets directory")
    return path


@router.post("/training/dataset-info", response_model=DatasetInfoResponse)
async def get_dataset_info(request: DatasetInfoRequest) -> DatasetInfoResponse:
    """
    Get information about a dataset.

    Analyzes the dataset structure and returns metadata including
    number of classes, class distribution, recommended architecture, etc.

    Args:
        request: DatasetInfoRequest with dataset path

    Returns:
        DatasetInfoResponse: Dataset information

    Raises:
        HTTPException: 404 if dataset not found, 400 if invalid
    """
    dataset_path = _confined_dataset_path(request.dataset_path)

    if not dataset_path.exists():
        raise HTTPException(404, f"Dataset path not found: {request.dataset_path}")

    if not dataset_path.is_dir():
        raise HTTPException(400, f"Path is not a directory: {request.dataset_path}")

    try:
        detector = DatasetDetector(dataset_path)
        info = await asyncio.to_thread(detector.detect)

        return DatasetInfoResponse(
            dataset_path=str(info["dataset_path"]),
            has_train_test_split=info["has_train_test_split"],
            num_classes=info["num_classes"],
            class_names=info["class_names"],
            total_images=info["total_images"],
            class_distribution=info["class_distribution"],
            sample_image_shape=info.get("sample_image_shape"),
            recommended_complexity=info["recommended_complexity"],
            is_balanced=info["is_balanced"],
        )
    except Exception as e:
        logger.exception("Dataset analysis failed")
        raise HTTPException(500, "Failed to analyze dataset") from e


@router.post(
    "/training/start",
    response_model=TrainingJobResponse,
    dependencies=[Depends(idempotency)],
    responses=IDEMPOTENCY_RESPONSES,
)
async def start_training_job(
    request: TrainingJobRequest, background_tasks: BackgroundTasks
) -> TrainingJobResponse:
    """
    Start a new training job.

    Creates a training job that runs in the background. The job can be
    monitored using the job_id returned in the response.

    Args:
        request: TrainingJobRequest with training parameters
        background_tasks: FastAPI background tasks

    Returns:
        TrainingJobResponse: Job information

    Raises:
        HTTPException: 404 if dataset not found, 400 if invalid parameters
    """
    dataset_path = _confined_dataset_path(request.dataset_path)

    if not dataset_path.exists():
        raise HTTPException(404, f"Dataset path not found: {request.dataset_path}")
    # The job must train on the checked path, not re-read what the client sent.
    request = request.model_copy(update={"dataset_path": str(dataset_path)})

    # Generate job ID
    job_id = str(uuid.uuid4())
    created_at = datetime.now(UTC)

    # Initialize job status
    stage_job(
        background_tasks,
        training_jobs,
        job_id,
        TrainingStatusResponse(
            job_id=job_id,
            status=JobStatus.QUEUED,
            progress=0.0,
            current_epoch=None,
            total_epochs=request.num_epochs,
            current_metrics=None,
            final_results=None,
            error=None,
            created_at=created_at,
            started_at=None,
            completed_at=None,
        ),
    )

    # Start training in background
    background_tasks.add_task(run_training_job, job_id, request)

    return TrainingJobResponse(
        job_id=job_id,
        status=JobStatus.QUEUED,
        message="Training job has been queued and will start shortly",
        created_at=created_at,
    )


@router.get(
    "/training/status/{job_id}",
    response_model=TrainingStatusResponse,
    responses={404: error_response("Unknown training job")},
)
async def get_training_status(job_id: str) -> TrainingStatusResponse:
    """
    Get status of a training job.

    Args:
        job_id: Training job ID

    Returns:
        TrainingStatusResponse: Job status and progress

    Raises:
        HTTPException: 404 if job not found
    """
    job = training_jobs.get(job_id)
    if job is None:
        raise HTTPException(404, f"Training job not found: {job_id}")

    return job


@router.get(
    "/training/jobs",
    response_model=TrainingJobsListResponse,
    responses={400: error_response("The cursor is not valid, or is combined with skip")},
)
async def list_training_jobs(
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description="Jobs per page")
    ] = DEFAULT_JOBS_PAGE,
    skip: Annotated[int, Query(ge=0, description="Jobs to skip")] = 0,
    cursor: Annotated[
        str | None,
        Query(description="`next_cursor` of the previous page; not allowed together with `skip`"),
    ] = None,
) -> TrainingJobsListResponse:
    """
    List training jobs, newest first, a page at a time.

    Args:
        limit: Maximum number of jobs to return
        skip: Number of jobs to skip
        cursor: ``next_cursor`` of the previous page (instead of skip)

    Returns:
        TrainingJobsListResponse: A page of jobs, and the cursor of the next page if there is one

    Raises:
        HTTPException: 400 if the cursor is invalid or is combined with skip
    """
    newest_first = sorted(training_jobs.values(), key=_job_position, reverse=True)
    after = _position_after(cursor, skip)
    remaining = (
        newest_first
        if after is None
        else [job for job in newest_first if _job_position(job) < after]
    )
    page = remaining[skip : skip + limit]
    more = len(remaining) > skip + limit
    return TrainingJobsListResponse(
        jobs=page,
        total=len(newest_first),
        next_cursor=_jobs_cursor(page[-1]) if page and more else None,
    )


def _require_training_job(job_id: str) -> str:
    """Dependency: the job id, or a 404 before any stream starts."""
    if job_id not in training_jobs:
        raise HTTPException(404, f"Training job not found: {job_id}")
    return job_id


@router.get(
    "/training/jobs/{job_id}/events",
    response_class=EventSourceResponse,
    responses={
        404: error_response("Unknown training job"),
    },
)
async def stream_training_events(
    job_id: str = Depends(_require_training_job),
) -> AsyncGenerator[TrainingStatusResponse]:
    """
    Stream a training job's status as Server-Sent Events.

    The first event is the job's current status, each later event is a change, and the stream
    ends after a terminal one (completed, failed or cancelled). Every event is a
    ``TrainingStatusResponse``. Use GET /training/status/{job_id} for a single read.
    """

    def snapshot() -> TrainingStatusResponse | None:
        return training_jobs.get(job_id)

    def is_terminal(event: TrainingStatusResponse) -> bool:
        return event.status in _TERMINAL_STATUSES

    async with aclosing(
        stream_job_events(training_events, job_id, snapshot, is_terminal)
    ) as events:
        async for event in events:
            yield event


@router.delete(
    "/training/jobs/{job_id}",
    response_model=MessageResponse,
    responses={404: error_response("Unknown training job")},
)
async def cancel_training_job(job_id: str) -> MessageResponse:
    """
    Cancel a training job.

    Note: This only removes the job from the list. Active training
    cannot be stopped once started in the current implementation.

    Args:
        job_id: Training job ID

    Returns:
        dict: Success message

    Raises:
        HTTPException: 404 if job not found
    """
    if job_id not in training_jobs:
        raise HTTPException(404, f"Training job not found: {job_id}")

    training_jobs.update(job_id, status=JobStatus.CANCELLED, completed_at=datetime.now(UTC))
    publish_training_status(job_id)
    training_jobs.remove(job_id)
    return MessageResponse(message="Training job cancelled successfully")


def _final_results(metrics: dict[str, float], model_path: Path | None) -> TrainingResults:
    """Build the typed results of a finished run; scores the trainer omitted stay None."""
    return TrainingResults(
        accuracy=metrics.get("accuracy"),
        loss=metrics.get("loss"),
        train_accuracy=metrics.get("train_accuracy"),
        train_loss=metrics.get("train_loss"),
        val_accuracy=metrics.get("val_accuracy"),
        val_loss=metrics.get("val_loss"),
        test_accuracy=metrics.get("test_accuracy"),
        test_loss=metrics.get("test_loss"),
        model_path=str(model_path) if model_path else None,
    )


def _epoch_reporter(job_id: str) -> Callable[[int, Mapping[str, float]], None]:
    """Return an epoch callback that is safe to call from the training thread.

    Keras reports epochs from a worker thread, while job state and event streams live on the
    event loop, so each report is handed to the loop instead of touching them directly.
    """
    loop = asyncio.get_running_loop()

    def report(epoch_index: int, logs: Mapping[str, float]) -> None:
        loop.call_soon_threadsafe(record_epoch, job_id, epoch_index, dict(logs))

    return report


async def run_training_job(job_id: str, request: TrainingJobRequest) -> None:
    """
    Background task to run training job.

    Args:
        job_id: Training job ID
        request: Training job request parameters
    """
    try:
        # Cancellation can remove a queued job before its background callback starts.
        job = training_jobs.get(job_id)
        if job is None or job.status != JobStatus.QUEUED:
            return
        training_jobs.update(job_id, status=JobStatus.RUNNING, started_at=datetime.now(UTC))
        publish_training_status(job_id)

        dataset_path = Path(request.dataset_path)

        # Create hyperparameter search space if optimization is enabled
        search_space = None
        if request.optimize_hyperparameters:
            if request.search_space_type == "quick":
                search_space = HyperparameterSpace.quick()
            elif request.search_space_type == "default":
                search_space = HyperparameterSpace.default()
            else:
                # Full search space
                search_space = HyperparameterSpace(
                    learning_rates=[0.0001, 0.0005, 0.001, 0.005, 0.01],
                    batch_sizes=[16, 32, 64, 128],
                    dropout_rates=[0.2, 0.3, 0.4, 0.5],
                    architectures=[
                        ArchitectureComplexity.SIMPLE,
                        ArchitectureComplexity.MEDIUM,
                        ArchitectureComplexity.DEEP,
                    ],
                    num_epochs=[20, 30, 40, 50],
                )

        # Detect dataset and create config
        detector = DatasetDetector(dataset_path)
        working_dir = _training_working_dir()
        working_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Training working directory: %s", working_dir)
        config = detector.create_config(
            project_name=request.project_name,
            working_dir=working_dir,
        )

        # Override with user parameters
        config.num_epochs = request.num_epochs
        config.batch_size = request.batch_size
        config.learning_rate = request.learning_rate
        config.dropout_rate = request.dropout_rate
        config.validation_split = request.validation_split
        config.test_split = request.test_split
        config.data_percent = request.data_percent
        config.use_early_stopping = request.use_early_stopping
        config.early_stopping_patience = request.early_stopping_patience
        config.use_model_checkpoint = request.use_model_checkpoint
        config.min_accuracy_to_save = request.min_accuracy_to_save
        config.architecture_complexity = request.architecture_complexity

        # Create orchestrator
        orchestrator = TrainingOrchestrator(
            config=config,
            data_loader=None,
            optimize_hyperparameters=request.optimize_hyperparameters,
            optimizer_type=request.optimizer_type,
            search_space=search_space,
            max_trials=request.max_trials,
            on_epoch=None if request.optimize_hyperparameters else _epoch_reporter(job_id),
        )

        results = await asyncio.to_thread(orchestrator.run, plot=False)

        # Update job with results
        training_jobs.update(
            job_id,
            status=JobStatus.COMPLETED,
            progress=100.0,
            completed_at=datetime.now(UTC),
            final_results=_final_results(results["metrics"], results["model_path"]),
        )
        publish_training_status(job_id)

    except Exception:
        # Update job with error
        logger.exception("Training job %s failed", job_id)
        training_jobs.update(
            job_id,
            status=JobStatus.FAILED,
            error="Training failed",
            completed_at=datetime.now(UTC),
        )
        publish_training_status(job_id)
