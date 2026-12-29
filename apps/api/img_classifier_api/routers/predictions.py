"""Router for prediction endpoints."""

import asyncio
import base64
import hashlib
import logging
import os
import uuid
from typing import Annotated

import cv2
import numpy as np
from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from img_classifier_api.batch_notifications import failure_message, report_success
from img_classifier_api.comparison import (
    DEFAULT_FILENAME,
    PREDICTION_FAILED,
    ComparePredictionResponse,
    EncodedImage,
    compare_models,
)
from img_classifier_api.crud.predictions import create_prediction
from img_classifier_api.database import get_db
from img_classifier_api.schemas import PredictionResponse, error_response
from img_classifier_api.upload_limit import max_upload_bytes, read_comparison_image

logger = logging.getLogger(__name__)

_THUMBNAIL_SIZE = (100, 100)
_MAX_BATCH_FILES = 100
_UPLOAD_TOO_LARGE = "The image exceeds the configured upload limit"


class BatchPredictionResult(BaseModel):
    """A file of a batch that was classified."""

    filename: str | None
    prediction: PredictionResponse


class BatchPredictionError(BaseModel):
    """A file of a batch that could not be classified."""

    filename: str | None
    error: str


class BatchPredictionResponse(BaseModel):
    """Summary of a batch prediction."""

    total: int
    successful: int
    failed: int
    results: list[BatchPredictionResult]
    errors: list[BatchPredictionError]


router = APIRouter()


# ---------------------------------------------------------------------------
# Core prediction helper (no HTTP, no DB — reusable by batch/compare)
# ---------------------------------------------------------------------------


def _validate_image_type(file: UploadFile) -> None:
    """Check the supplied MIME type before decoding the image."""
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(400, "File must be an image")


async def _run_prediction(
    request: Request,
    file: UploadFile,
    model_name: str | None,
) -> tuple[PredictionResponse, bytes, np.ndarray]:
    """Run inference on *file* and return the response plus raw bytes and image array.

    Returns:
        (PredictionResponse, raw_contents_bytes, decoded_image_ndarray)

    Raises:
        HTTPException on validation or inference errors.
    """
    _validate_image_type(file)

    # Read with size guard (before model lookup so 413 is always reachable)
    max_size = max_upload_bytes(os.environ)
    contents = await file.read(max_size + 1)
    return await predict_bytes(request.app, contents, model_name)


async def predict_bytes(
    app: FastAPI, contents: bytes | EncodedImage, model_name: str | None
) -> tuple[PredictionResponse, bytes, np.ndarray]:
    """Validate and classify an encoded image against the process's loaded models."""
    upload = contents if isinstance(contents, EncodedImage) else EncodedImage(contents)
    contents = upload.contents
    model_manager = app.state.model_manager
    max_size = max_upload_bytes(os.environ)
    if not contents:
        raise HTTPException(400, "Empty image")
    if len(contents) > max_size:
        raise HTTPException(
            413,
            f"File too large. Maximum allowed size is {max_size // (1024 * 1024)} MB.",
        )

    # Get model and info
    try:
        model = model_manager.get_model(model_name)
        info = model_manager.get_info(model_name)
    except ValueError as e:
        raise HTTPException(404, str(e))

    # Decode image (validates actual file headers, not just MIME)
    image = upload.pixels
    if image is None:
        raise HTTPException(400, "Unable to decode image. Ensure the file is a valid image.")

    # Resize to model input shape
    input_shape = tuple(info.input_shape[:2])
    image_resized = cv2.resize(image, input_shape)

    # Normalize and predict
    image_array = np.asarray(image_resized, dtype=np.float32) / 255.0
    image_batch = np.expand_dims(image_array, axis=0)
    raw_predictions = await asyncio.to_thread(model.predict_on_batch, image_batch)
    probabilities = raw_predictions[0]

    predicted_idx = int(np.argmax(probabilities))
    predicted_class = info.class_names[predicted_idx]
    confidence = float(probabilities[predicted_idx])
    prob_dict = {
        class_name: float(prob) for class_name, prob in zip(info.class_names, probabilities)
    }

    response = PredictionResponse(
        class_name=predicted_class,
        confidence=confidence,
        probabilities=prob_dict,
        model_name=info.name,
    )
    return response, contents, image


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/predict",
    response_model=PredictionResponse,
    responses={
        400: error_response("The upload is empty or is not a decodable image"),
        404: error_response("The requested or active model is unavailable"),
        413: error_response(_UPLOAD_TOO_LARGE),
        500: error_response(PREDICTION_FAILED),
    },
)
async def predict_image(
    request: Request,
    *,
    file: Annotated[UploadFile, File()],
    model_name: str | None = None,
    save_to_history: bool = True,
    user_session: str | None = None,
    db: Annotated[Session, Depends(get_db)],
) -> PredictionResponse:
    """Predict the class of an uploaded image.

    Args:
        request: FastAPI request object
        file: Image file to classify
        model_name: Optional model name (uses current model if not specified)
        save_to_history: Whether to save prediction to database (default: True)
        user_session: Optional user session identifier for tracking
        db: Database session (injected by FastAPI)

    Returns:
        PredictionResponse with class prediction and confidence
    """
    try:
        result, contents, image = await _run_prediction(request, file, model_name)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(PREDICTION_FAILED)
        raise HTTPException(500, PREDICTION_FAILED) from e

    if save_to_history:
        info = request.app.state.model_manager.get_info(model_name)
        image_hash = hashlib.sha256(contents).hexdigest()
        thumbnail = cv2.resize(image, _THUMBNAIL_SIZE)
        _, buffer = cv2.imencode(".jpg", thumbnail)
        thumbnail_b64 = base64.b64encode(buffer.tobytes()).decode("utf-8")
        create_prediction(
            db,
            {
                "image_name": file.filename or DEFAULT_FILENAME,
                "image_hash": image_hash,
                "model_name": info.name,
                "predicted_class": result.class_name,
                "confidence": result.confidence,
                "probabilities": result.probabilities,
                "image_thumbnail": thumbnail_b64,
                "user_session": user_session,
            },
        )

    return result


@router.post(
    "/predict/batch",
    responses={400: error_response(f"The batch contains more than {_MAX_BATCH_FILES} files")},
)
async def batch_predict(
    request: Request,
    *,
    files: Annotated[list[UploadFile], File()],
    model_name: str | None = None,
    save_to_history: bool = True,
    user_session: str | None = None,
    db: Annotated[Session, Depends(get_db)],
) -> BatchPredictionResponse:
    """Batch prediction endpoint with WebSocket progress updates.

    Args:
        request: FastAPI request object
        files: List of image files to classify
        model_name: Optional model name
        save_to_history: Whether to save predictions to database
        user_session: Optional user session identifier
        db: Database session (injected by FastAPI)

    Returns:
        BatchPredictionResponse: Summary of batch predictions
    """
    ws_manager = request.app.state.ws_manager
    total_files = len(files)
    batch_id = str(uuid.uuid4())
    results = []
    errors = []

    if total_files > _MAX_BATCH_FILES:
        raise HTTPException(400, f"Too many files. Maximum batch size is {_MAX_BATCH_FILES}.")

    if ws_manager:
        await ws_manager.send_batch_progress(batch_id, 0, total_files, "Starting batch processing")

    for idx, file in enumerate(files):
        try:
            result, contents, image = await _run_prediction(request, file, model_name)

            if save_to_history:
                info = request.app.state.model_manager.get_info(model_name)
                image_hash = hashlib.sha256(contents).hexdigest()
                thumbnail = cv2.resize(image, _THUMBNAIL_SIZE)
                _, buffer = cv2.imencode(".jpg", thumbnail)
                thumbnail_b64 = base64.b64encode(buffer.tobytes()).decode("utf-8")
                create_prediction(
                    db,
                    {
                        "image_name": file.filename or DEFAULT_FILENAME,
                        "image_hash": image_hash,
                        "model_name": info.name,
                        "predicted_class": result.class_name,
                        "confidence": result.confidence,
                        "probabilities": result.probabilities,
                        "image_thumbnail": thumbnail_b64,
                        "user_session": user_session,
                    },
                )

            results.append(BatchPredictionResult(filename=file.filename, prediction=result))

            if ws_manager:
                await report_success(ws_manager, batch_id, idx, total_files)
        except HTTPException as refusal:
            logger.warning(failure_message(idx, refusal))
            errors.append(BatchPredictionError(filename=file.filename, error=refusal.detail))
        except Exception as e:
            # Preserve traceback locations without exposing upload names in exception text.
            logger.warning(
                failure_message(idx, e),
                exc_info=RuntimeError(PREDICTION_FAILED).with_traceback(e.__traceback__),
            )
            errors.append(BatchPredictionError(filename=file.filename, error=PREDICTION_FAILED))

    if ws_manager:
        await ws_manager.send_batch_progress(
            batch_id, total_files, total_files, "Batch processing complete"
        )

    return BatchPredictionResponse(
        total=total_files,
        successful=len(results),
        failed=len(errors),
        results=results,
        errors=errors,
    )


@router.post(
    "/predict/compare",
    response_model=ComparePredictionResponse,
    responses={
        400: error_response("No models are available for comparison"),
        413: error_response(_UPLOAD_TOO_LARGE),
    },
)
async def compare_predictions(
    request: Request,
    *,
    file: Annotated[UploadFile, File()],
    model_names: Annotated[list[str] | None, Query()] = None,
) -> ComparePredictionResponse:
    """Compare predictions across multiple models for a single image.

    Args:
        request: FastAPI request object
        file: Image file to classify
        model_names: List of model names to compare (uses all loaded if not specified)

    Returns:
        ComparePredictionResponse: Predictions from each model
    """

    contents = EncodedImage(await read_comparison_image(file, max_upload_bytes(os.environ)))

    async def classify(name: str) -> tuple[PredictionResponse, bytes, np.ndarray]:
        """Reuse the bounded upload while retaining model-specific failures."""
        _validate_image_type(file)
        return await predict_bytes(request.app, contents, name)

    return await compare_models(request.app, file.filename, model_names, classify)
