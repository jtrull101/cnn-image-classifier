"""Router for model management endpoints."""

import asyncio
import logging
import os
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from img_classifier_api.model_paths import DISCOVERY_SEGMENT, model_load_name
from img_classifier_api.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_NAME_BYTES,
    InvalidCursorError,
    PageCursor,
    PageLimit,
    PageSkip,
    page_by_name,
)
from img_classifier_api.schemas import (
    AvailableModelsResponse,
    LoadModelResponse,
    MessageResponse,
    ModelInfo,
    error_response,
)

logger = logging.getLogger(__name__)


def _get_allowed_model_dirs() -> list[Path]:
    """Return the resolved list of directories from which models may be loaded."""
    dirs: list[Path] = [
        (Path.home() / ".local" / "share" / "img_classifier" / "models").resolve(),
        (Path.cwd() / "models").resolve(),
    ]
    env_dir = os.environ.get("IMG_CLASSIFIER_MODEL_DIR", "").strip()
    if env_dir:
        dirs.append(Path(env_dir).resolve())
    return dirs


class DiscoveredModelsResponse(BaseModel):
    """Response for discovered model files."""

    model_files: list[str]
    count: int


router = APIRouter()


@router.get(
    "/models",
    response_model=AvailableModelsResponse,
    responses={400: error_response("The cursor is not valid, or is combined with skip")},
)
async def list_models(
    request: Request,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    skip: PageSkip = 0,
    cursor: PageCursor = None,
) -> AvailableModelsResponse:
    """List loaded models by name, a page at a time.

    Args:
        request: FastAPI request object
        limit: Maximum number of models to return
        skip: Number of models to skip (old clients; prefer ``cursor``)
        cursor: ``next_cursor`` of the previous page

    Returns:
        AvailableModelsResponse: A page of models, the current active model and the next cursor

    Raises:
        HTTPException: 400 if the cursor is invalid or is combined with skip
    """
    return model_page(request.app, limit, cursor, skip)


def model_page(
    app: FastAPI, limit: int, cursor: str | None, skip: int = 0
) -> AvailableModelsResponse:
    """Read a name-ordered page from the model manager shared by both transports."""
    model_manager = app.state.model_manager
    models = list(model_manager.model_info.values())
    try:
        page, next_cursor = page_by_name(models, lambda model: model.name, limit, cursor, skip)
    except InvalidCursorError as error:
        raise HTTPException(400, str(error)) from None
    return AvailableModelsResponse(
        models=list(page),
        current_model=model_manager.current_model_name,
        total=len(models),
        next_cursor=next_cursor,
    )


@router.get(f"/models/{DISCOVERY_SEGMENT}", response_model=DiscoveredModelsResponse)
async def discover_models(request: Request) -> DiscoveredModelsResponse:
    """Re-scan for available model files in default directories.

    Args:
        request: FastAPI request object

    Returns:
        DiscoveredModelsResponse: List of discovered model file paths
    """
    return discover_model_files(request.app)


def discover_model_files(app: FastAPI) -> DiscoveredModelsResponse:
    """Scan the configured directories for both transports."""
    model_manager = app.state.model_manager
    discovered = model_manager.discover_models()
    return DiscoveredModelsResponse(
        model_files=[str(path) for path in discovered],
        count=len(discovered),
    )


class LoadModelRequest(BaseModel):
    """Request body for loading a model."""

    model_path: str = Field(..., description="File path to the model")
    model_name: str | None = Field(None, description="Optional custom name for the model")


@router.post(
    "/models/load",
    response_model=LoadModelResponse,
    responses={
        400: error_response(
            "The path and model name must be nonblank. The alias or filename stem must "
            f"contain no slash and cannot be '.', '..' or '{DISCOVERY_SEGMENT}'."
        ),
        404: error_response("Model file not found"),
        500: error_response("Error loading model"),
    },
)
async def load_model_endpoint(
    request_body: LoadModelRequest, request: Request
) -> LoadModelResponse:
    """Load a model from a file path.

    The supplied path must resolve to a location inside one of the configured
    allowed model directories (``IMG_CLASSIFIER_MODEL_DIR`` env var or the
    built-in defaults).  Paths outside those directories are rejected with 403
    to prevent path-traversal attacks.

    Args:
        request_body: LoadModelRequest with model_path and optional model_name
        request: FastAPI request object

    Returns:
        dict: Success message with loaded model name

    Raises:
        HTTPException: 403 if path not allowed, 404 if file not found, 500 on load error
    """
    return await load_model_file(request.app, request_body)


async def load_model_file(app: FastAPI, request_body: LoadModelRequest) -> LoadModelResponse:
    """Confine the resolved path before loading a model into the shared registry."""
    model_manager = app.state.model_manager
    try:
        safe_path = Path(request_body.model_path).resolve()
        if not request_body.model_path.strip():
            raise HTTPException(400, "Invalid model path or name")
        allowed_dirs = _get_allowed_model_dirs()
        try:
            name = model_load_name(safe_path, request_body.model_name, allowed_dirs)
        except ValueError as error:
            raise HTTPException(400, "Invalid model path or name") from error
        except PermissionError:
            logger.warning(
                "Refused model path %s; allowed directories: %s",
                safe_path,
                [str(d) for d in allowed_dirs],
            )
            raise HTTPException(403, "Model path is not within an allowed directory")
        if len(name.encode()) > MAX_NAME_BYTES:
            raise HTTPException(422, "Model name too long")
        loaded_name = await asyncio.to_thread(
            model_manager.load_model, safe_path, request_body.model_name
        )
        return LoadModelResponse(message="Model loaded successfully", model_name=loaded_name)
    except HTTPException:
        raise
    except FileNotFoundError as e:
        logger.warning("Model load failed: %s", e)
        raise HTTPException(404, "Model file not found") from e
    except Exception as e:
        logger.exception("Model load failed")
        raise HTTPException(500, "Error loading model") from e


@router.get(
    "/models/{model_name}",
    response_model=ModelInfo,
    responses={404: error_response("Model not found")},
)
async def get_model_info(model_name: str, request: Request) -> ModelInfo:
    """Get information about a specific loaded model.

    Args:
        model_name: Name of the model
        request: FastAPI request object

    Returns:
        ModelInfo: Model information

    Raises:
        HTTPException: 404 if model not found
    """
    model_manager = request.app.state.model_manager
    try:
        return model_manager.get_info(model_name)
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.post(
    "/models/{model_name}/activate",
    response_model=MessageResponse,
    responses={404: error_response("Model not found")},
)
async def activate_model(model_name: str, request: Request) -> MessageResponse:
    """Set a model as the current active model.

    Args:
        model_name: Name of the model to activate
        request: FastAPI request object

    Returns:
        MessageResponse: Success message

    Raises:
        HTTPException: 404 if model not found
    """
    return activate_loaded_model(request.app, model_name)


def activate_loaded_model(app: FastAPI, model_name: str) -> MessageResponse:
    """Select a loaded model for subsequent predictions."""
    model_manager = app.state.model_manager
    try:
        model_manager.set_current_model(model_name)
        return MessageResponse(message=f"Model '{model_name}' is now active")
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.delete(
    "/models/{model_name}",
    response_model=MessageResponse,
    responses={404: error_response("Model not found")},
)
async def unload_model(model_name: str, request: Request) -> MessageResponse:
    """Unload a model from memory.

    Removes the model from the in-memory registry. The model file on disk is not
    affected.  If the unloaded model was the active model, the active model is
    automatically switched to another loaded model if one is available.

    Args:
        model_name: Name of the model to unload
        request: FastAPI request object

    Returns:
        MessageResponse: Success message

    Raises:
        HTTPException: 404 if model not found
    """
    return unload_registered_model(request.app, model_name)


def unload_registered_model(app: FastAPI, model_name: str) -> MessageResponse:
    """Remove a registry entry without deleting the underlying file."""
    model_manager = app.state.model_manager
    try:
        model_manager.unload_model(model_name)
        return MessageResponse(message=f"Model '{model_name}' unloaded successfully")
    except ValueError as e:
        raise HTTPException(404, str(e))
