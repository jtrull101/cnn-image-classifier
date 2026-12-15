"""Shared Pydantic models for API requests and responses."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from img_classifier_api.compute_device import DeviceKind


class ExportFormat(StrEnum):
    """Supported export formats for prediction history."""

    JSON = "json"
    CSV = "csv"


def error_response(description: str) -> dict[str, Any]:
    """Declare an error response for a route's ``responses`` argument.

    The body is always a ``Problem`` document: ``problem.install`` fills in its schema and media
    type for every 4xx and 5xx response in the spec.
    """
    return {"description": description}


def html_or_json(model: type[BaseModel]) -> dict[str, Any]:
    """Declare a 200 that is ``model`` as JSON, or an HTML fragment for HTMX requests."""
    return {"model": model, "content": {"text/html": {"schema": {"type": "string"}}}}


class MessageResponse(BaseModel):
    """Generic single-message response."""

    message: str


class LoadModelResponse(BaseModel):
    """Response after loading a model."""

    message: str
    model_name: str


class HealthCheckResponse(BaseModel):
    """Health check response."""

    status: str
    models_loaded: int
    current_model: str | None
    websocket_connections: int
    compute_device: DeviceKind
    gpu_count: int


class ModelInfo(BaseModel):
    """Information about a loaded model."""

    name: str
    path: str
    num_classes: int
    class_names: list[str]
    input_shape: list[int]
    accuracy: float | None = None


class AvailableModelsResponse(BaseModel):
    """Response listing available models."""

    models: list[ModelInfo]
    current_model: str | None = None
    total: int = Field(..., description="Number of models in all pages")
    next_cursor: str | None = Field(
        None, description="Pass as `cursor` to get the next page; null on the last page"
    )


class PredictionResponse(BaseModel):
    """Response from a prediction request."""

    class_name: str = Field(..., description="The predicted class label")
    confidence: float = Field(..., description="Confidence score for the prediction")
    probabilities: dict[str, float] = Field(..., description="Probability for each class")
    model_name: str = Field(..., description="Name of the model used")
