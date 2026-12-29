"""Shared multi-model inference for HTTP and gRPC."""

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from functools import cached_property

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from img_classifier_api.schemas import PredictionResponse

logger = logging.getLogger(__name__)
DEFAULT_FILENAME = "unknown.jpg"
PREDICTION_FAILED = "Prediction failed"
NO_MODELS = "No models available for comparison"


@dataclass(frozen=True)
class EncodedImage:
    """Keep one upload and its lazy decode local to the current request."""

    contents: bytes

    @cached_property
    def pixels(self) -> np.ndarray | None:
        """Decode once, including when OpenCV cannot read the upload."""
        return cv2.imdecode(np.frombuffer(self.contents, np.uint8), cv2.IMREAD_COLOR)


class ComparePredictionResponse(BaseModel):
    """Response for multi-model comparison."""

    image_name: str
    predictions: dict[str, PredictionResponse]


async def compare_models(
    app: FastAPI,
    image_name: str | None,
    model_names: Sequence[str] | None,
    classify: Callable[[str], Awaitable[tuple[PredictionResponse, bytes, np.ndarray]]],
) -> ComparePredictionResponse:
    """Snapshot model names and retain successful results if another model fails."""
    names = tuple(app.state.model_manager.models) if model_names is None else model_names
    if not names:
        raise HTTPException(400, NO_MODELS)

    predictions: dict[str, PredictionResponse] = {}
    for model_name in dict.fromkeys(names):
        try:
            result, _, _ = await classify(model_name)
            predictions[model_name] = result
        except Exception as error:
            logger.error(
                "Inference failed during model comparison",
                exc_info=RuntimeError(PREDICTION_FAILED).with_traceback(error.__traceback__),
            )
            predictions[model_name] = PredictionResponse(
                class_name="ERROR",
                confidence=0.0,
                probabilities={},
                model_name=model_name,
            )

    return ComparePredictionResponse(
        image_name=image_name or DEFAULT_FILENAME,
        predictions=predictions,
    )
