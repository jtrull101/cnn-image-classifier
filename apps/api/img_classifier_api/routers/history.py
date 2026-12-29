"""Router for prediction history endpoints."""

import html
import logging
from datetime import datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from img_classifier_api.crud.history_sync import (
    HistoryTimestamp,
    ImportedPrediction,
    save_once,
    stored_hashes,
)
from img_classifier_api.crud.predictions import (
    count_predictions,
    delete_prediction,
    export_predictions,
    get_prediction_by_id,
    get_predictions,
)
from img_classifier_api.database import get_db
from img_classifier_api.models.prediction import PredictionHistory
from img_classifier_api.pagination import InvalidCursorError, decode_page_cursor, encode_cursor
from img_classifier_api.routers._constants import (
    _HTMX_REQUEST_HEADER,
    _HTMX_REQUEST_VALUE,
    _MEDIA_TYPE_CSV,
    _MEDIA_TYPE_JSON,
)
from img_classifier_api.schemas import ExportFormat, MessageResponse, html_or_json
from img_classifier_api.timestamps import UtcDatetime

_TIMESTAMP_FORMAT = "%b %d, %Y %I:%M %p"
_FILENAME_TIMESTAMP_FORMAT = "%Y%m%d_%H%M%S"


class PredictionHistoryItem(BaseModel):
    """Prediction history item for API response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    timestamp: UtcDatetime
    image_name: str
    image_hash: str | None
    model_name: str
    predicted_class: str
    confidence: float
    probabilities: dict[str, float]
    image_thumbnail: str | None
    user_session: str | None


class ExportedPrediction(BaseModel):
    """One record of the JSON history export."""

    id: int
    timestamp: UtcDatetime | None
    image_name: str
    image_hash: str | None
    model_name: str
    predicted_class: str
    confidence: float
    probabilities: dict[str, float]
    image_thumbnail: str | None
    user_session: str | None


class PredictionHistoryResponse(BaseModel):
    """Response for paginated prediction history."""

    predictions: list[PredictionHistoryItem]
    total: int
    skip: int
    limit: int
    next_cursor: str | None = Field(
        None, description="Pass as `cursor` to get the next page; null on the last page"
    )


class SyncRequest(BaseModel):
    """Request body for syncing local storage with server."""

    # Validate individual rows after transport parsing so one bad item cannot reject the batch.
    predictions: list[dict[str, object]] = Field(
        ..., description="List of predictions from local storage"
    )


class SyncError(BaseModel):
    """A single sync failure entry."""

    prediction: str
    error: str


class SyncResponse(BaseModel):
    """Response for the history/sync endpoint."""

    message: str
    synced: int
    skipped: int
    errors: list[SyncError]
    total_processed: int


logger = logging.getLogger(__name__)

_SYNC_ERROR = "Could not be saved"
_BAD_CURSOR = "cursor is not valid"
_CURSOR_PARTS = 2  # timestamp and id

router = APIRouter()


def _position_after(cursor: str | None, skip: int) -> tuple[datetime, int] | None:
    """The (timestamp, id) a cursor points after, or a 400 for a cursor that is not usable."""
    try:
        parts = decode_page_cursor(cursor, skip, _CURSOR_PARTS)
    except InvalidCursorError as error:
        raise HTTPException(400, str(error)) from None
    if parts is None:
        return None
    try:
        return datetime.fromisoformat(parts[0]), int(parts[1])
    except ValueError:
        raise HTTPException(400, _BAD_CURSOR) from None


def _history_cursor(last: PredictionHistory) -> str:
    """The cursor that continues after ``last``."""
    return encode_cursor(cast(datetime, last.timestamp).isoformat(), str(last.id))


@router.get(
    "/history",
    response_model=None,
    responses={200: html_or_json(PredictionHistoryResponse)},
)
def get_history(
    request: Request,
    *,
    skip: Annotated[int, Query(ge=0, description="Number of records to skip")] = 0,
    limit: Annotated[int, Query(ge=1, le=1000, description="Maximum records to return")] = 100,
    cursor: Annotated[
        str | None,
        Query(description="`next_cursor` of the previous page; not allowed together with `skip`"),
    ] = None,
    model_name: Annotated[str | None, Query(description="Filter by model name")] = None,
    user_session: Annotated[str | None, Query(description="Filter by user session")] = None,
    db: Annotated[Session, Depends(get_db)],
) -> HTMLResponse | PredictionHistoryResponse:
    """
    Get paginated prediction history with optional filters.

    Returns HTML for HTMX requests, JSON for API requests.

    Args:
        request: FastAPI request object
        skip: Number of records to skip (for pagination)
        limit: Maximum number of records to return
        cursor: ``next_cursor`` of the previous page (instead of skip)
        model_name: Filter by model name
        user_session: Filter by user session ID
        db: Database session

    Returns:
        HTMLResponse or PredictionHistoryResponse: History data

    Raises:
        HTTPException: 400 if the cursor is invalid or is combined with skip
    """
    after = _position_after(cursor, skip)
    # One extra record tells whether another page follows.
    fetched = get_predictions(
        db,
        skip=skip,
        limit=limit + 1,
        model_name=model_name,
        user_session=user_session,
        after=after,
    )
    predictions = fetched[:limit]
    next_cursor = _history_cursor(predictions[-1]) if len(fetched) > limit else None
    total = count_predictions(db, model_name=model_name, user_session=user_session)

    # Check if this is an HTMX request
    is_htmx = request.headers.get(_HTMX_REQUEST_HEADER) == _HTMX_REQUEST_VALUE

    if is_htmx:
        # Return HTML for HTMX
        if not predictions:
            return HTMLResponse(
                """
                <div class="text-center text-base-content/80 py-4">
                    <p>No predictions yet</p>
                </div>
                """
            )

        html_parts = []
        for p in predictions:
            timestamp_str = (
                p.timestamp.strftime(_TIMESTAMP_FORMAT) if p.timestamp is not None else "Unknown"
            )
            confidence_pct = f"{p.confidence * 100:.1f}%" if p.confidence is not None else "N/A"

            html_parts.append(
                f"""
                <div class="flex items-center justify-between p-3 border-b border-base-300 hover:bg-base-200 transition">
                    <div class="flex-1">
                        <div class="flex items-center gap-2 mb-1">
                            <p class="font-semibold text-base-content">{html.escape(str(p.predicted_class))}</p>
                            <span class="badge badge-sm badge-success">{confidence_pct}</span>
                        </div>
                        <p class="text-xs text-base-content/80">{html.escape(str(p.image_name))}</p>
                        <p class="text-xs text-base-content/80">{timestamp_str}</p>
                    </div>
                    <div class="text-xs text-base-content/80">
                        {html.escape(str(p.model_name))}
                    </div>
                </div>
                """
            )

        return HTMLResponse("".join(html_parts))

    # Return JSON for API requests
    return PredictionHistoryResponse(
        predictions=[
            PredictionHistoryItem(
                id=cast(int, p.id),
                timestamp=cast(datetime, p.timestamp),
                image_name=cast(str, p.image_name),
                image_hash=cast(str | None, p.image_hash),
                model_name=cast(str, p.model_name),
                predicted_class=cast(str, p.predicted_class),
                confidence=cast(float, p.confidence),
                probabilities=p.get_probabilities(),
                image_thumbnail=cast(str | None, p.image_thumbnail),
                user_session=cast(str | None, p.user_session),
            )
            for p in predictions
        ],
        total=total,
        skip=skip,
        limit=limit,
        next_cursor=next_cursor,
    )


@router.get(
    "/history/export",
    responses={
        200: {
            "model": list[ExportedPrediction],
            "content": {_MEDIA_TYPE_CSV: {"schema": {"type": "string"}}},
        }
    },
)
def export_history(
    *,
    export_format: Annotated[ExportFormat, Query(description="Export format")] = ExportFormat.JSON,
    model_name: Annotated[str | None, Query(description="Filter by model name")] = None,
    start_date: Annotated[HistoryTimestamp | None, Query(description="Filter start date")] = None,
    end_date: Annotated[HistoryTimestamp | None, Query(description="Filter end date")] = None,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """
    Export prediction history as CSV or JSON.

    Args:
        export_format: Export format (json or csv)
        model_name: Filter by model name
        start_date: Filter by start date
        end_date: Filter by end date
        db: Database session

    Returns:
        Response: Exported data with appropriate content type
    """
    exported_data = export_predictions(
        db,
        export_format=export_format,
        model_name=model_name,
        start_date=start_date,
        end_date=end_date,
    )

    ts = datetime.now().strftime(_FILENAME_TIMESTAMP_FORMAT)
    if export_format is ExportFormat.CSV:
        return Response(
            content=exported_data,
            media_type=_MEDIA_TYPE_CSV,
            headers={"Content-Disposition": f"attachment; filename=predictions_{ts}.csv"},
        )
    return Response(
        content=exported_data,
        media_type=_MEDIA_TYPE_JSON,
        headers={"Content-Disposition": f"attachment; filename=predictions_{ts}.json"},
    )


@router.post("/history/sync", response_model=SyncResponse)
def sync_history(
    request: SyncRequest,
    *,
    db: Annotated[Session, Depends(get_db)],
) -> SyncResponse:
    """
    Sync local storage predictions with server database.

    This endpoint accepts predictions from browser localStorage and
    saves valid entries independently. A nonempty image_hash already stored
    or saved earlier in this request is skipped. Entries without a hash
    are saved individually. Timestamps without an offset are treated as UTC.

    Args:
        request: SyncRequest with list of predictions
        db: Database session

    Returns:
        dict: Summary of sync operation
    """
    synced = 0
    skipped = 0
    errors = []

    try:
        known = stored_hashes(db, request.predictions)
        for position, raw in enumerate(request.predictions, start=1):
            try:
                entry = ImportedPrediction.model_validate(raw)
                if save_once(db, entry, known, has_writes=bool(synced)):
                    synced += 1
                else:
                    skipped += 1
            except (ValueError, SQLAlchemyError) as failure:
                if not synced:
                    db.rollback()
                logger.warning("History item %d failed (%s)", position, type(failure).__name__)
                name = raw.get("image_name")
                errors.append(
                    SyncError(
                        prediction=name if isinstance(name, str) else "unknown", error=_SYNC_ERROR
                    )
                )
        if synced:
            db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "History storage unavailable") from None

    return SyncResponse(
        message="Sync completed",
        synced=synced,
        skipped=skipped,
        errors=errors,
        total_processed=len(request.predictions),
    )


@router.get("/history/{prediction_id}", response_model=PredictionHistoryItem)
def get_history_item(
    prediction_id: int,
    *,
    db: Annotated[Session, Depends(get_db)],
) -> PredictionHistoryItem:
    """
    Get a single prediction by ID.

    Args:
        prediction_id: Prediction ID
        db: Database session

    Returns:
        PredictionHistoryItem: Prediction details

    Raises:
        HTTPException: 404 if not found
    """
    prediction = get_prediction_by_id(db, prediction_id)
    if not prediction:
        raise HTTPException(404, "Prediction not found")

    return PredictionHistoryItem(
        id=cast(int, prediction.id),
        timestamp=cast(datetime, prediction.timestamp),
        image_name=cast(str, prediction.image_name),
        image_hash=cast(str | None, prediction.image_hash),
        model_name=cast(str, prediction.model_name),
        predicted_class=cast(str, prediction.predicted_class),
        confidence=cast(float, prediction.confidence),
        probabilities=prediction.get_probabilities(),
        image_thumbnail=cast(str | None, prediction.image_thumbnail),
        user_session=cast(str | None, prediction.user_session),
    )


@router.delete("/history/{prediction_id}", response_model=MessageResponse)
def delete_history_item(
    prediction_id: int,
    *,
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    """
    Delete a prediction by ID.

    Args:
        prediction_id: Prediction ID
        db: Database session

    Returns:
        MessageResponse: Success message

    Raises:
        HTTPException: 404 if not found
    """
    success = delete_prediction(db, prediction_id)
    if not success:
        raise HTTPException(404, "Prediction not found")

    return MessageResponse(message="Prediction deleted successfully")
