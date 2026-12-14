"""Sends every error as an RFC 9457 ``application/problem+json`` document.

``install`` registers the handlers and rewrites the OpenAPI spec, so the contract and the runtime
agree. ``detail`` stays a readable string, as it was for ``HTTPException``, so clients that show
``detail`` keep working; machine-readable facts go in the ``code`` and ``errors`` members.
Nothing the client sent is echoed back, and unexpected failures show only a fixed message.
"""

from collections.abc import Callable
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"
_ABOUT_BLANK = "about:blank"
_COMPONENT_PREFIX = "#/components/schemas/"
_PROBLEM_SCHEMA = "Problem"
_REPLACED_SCHEMAS = ("ErrorDetail", "HTTPValidationError", "ValidationError")
_FIRST_ERROR_STATUS = 400
_SERVER_ERROR = HTTPStatus.INTERNAL_SERVER_ERROR
_INVALID_REQUEST_DETAIL = "The request is invalid"
_SERVER_ERROR_DETAIL = "Internal server error"
_LOCATION_SEPARATOR = "."


class FieldError(BaseModel):
    """One invalid request field: where it is, what is wrong and the rule that failed."""

    model_config = ConfigDict(frozen=True)

    location: str
    message: str
    type: str


class Problem(BaseModel):
    """An RFC 9457 problem document, with ``code`` and ``errors`` as extension members."""

    model_config = ConfigDict(frozen=True)

    type: str = _ABOUT_BLANK
    title: str
    status: int
    detail: str | None = None
    instance: str | None = None
    code: str | None = None
    errors: tuple[FieldError, ...] | None = None


class ProblemError(HTTPException):
    """An HTTP error that also carries a machine-readable ``code`` for clients to branch on."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        code: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Create the error; ``code`` becomes the problem document's ``code`` member."""
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = code


def _response(
    request: Request,
    status_code: int,
    detail: str,
    *,
    headers: dict[str, str] | None = None,
    code: str | None = None,
    errors: tuple[FieldError, ...] | None = None,
) -> JSONResponse:
    """The problem document for a failure, as a response."""
    document = Problem(
        title=HTTPStatus(status_code).phrase,
        status=status_code,
        detail=detail,
        instance=request.url.path,
        code=code,
        errors=errors,
    )
    return JSONResponse(
        document.model_dump(mode="json", exclude_none=True),
        status_code=status_code,
        headers=headers,
        media_type=PROBLEM_MEDIA_TYPE,
    )


async def _http_exception(request: Request, error: Exception) -> JSONResponse:
    """Answer an HTTP error, keeping the headers it set (``Allow``, ``WWW-Authenticate``)."""
    assert isinstance(error, StarletteHTTPException)
    code = error.code if isinstance(error, ProblemError) else None
    detail = error.detail if isinstance(error.detail, str) else HTTPStatus(error.status_code).phrase
    return _response(
        request, error.status_code, detail, headers=dict(error.headers or {}), code=code
    )


async def _validation_error(request: Request, error: Exception) -> JSONResponse:
    """Answer an invalid request with one entry per field, leaving out the submitted values."""
    assert isinstance(error, RequestValidationError)
    fields = tuple(
        FieldError(
            location=_LOCATION_SEPARATOR.join(str(part) for part in item["loc"]),
            message=item["msg"],
            type=item["type"],
        )
        for item in error.errors()
    )
    return _response(
        request, HTTPStatus.UNPROCESSABLE_ENTITY, _INVALID_REQUEST_DETAIL, errors=fields
    )


async def _unexpected_error(request: Request, _error: Exception) -> JSONResponse:
    """Answer any other failure with a fixed message; the server's own log keeps the cause."""
    return _response(request, _SERVER_ERROR, _SERVER_ERROR_DETAIL)


def _as_problem_references(spec: dict[str, Any]) -> dict[str, Any]:
    """Point every declared error response at the Problem schema, and drop the old schemas."""
    reference = {"$ref": f"{_COMPONENT_PREFIX}{_PROBLEM_SCHEMA}"}
    for operations in spec.get("paths", {}).values():
        for operation in operations.values():
            for code, response in operation.get("responses", {}).items():
                if code.isdigit() and int(code) >= _FIRST_ERROR_STATUS:
                    response["content"] = {PROBLEM_MEDIA_TYPE: {"schema": reference}}
    schemas = spec.setdefault("components", {}).setdefault("schemas", {})
    for name in _REPLACED_SCHEMAS:
        schemas.pop(name, None)
    document = Problem.model_json_schema(ref_template=f"{_COMPONENT_PREFIX}{{model}}")
    for name, definition in document.pop("$defs", {}).items():
        schemas[name] = definition
    schemas[_PROBLEM_SCHEMA] = document
    return spec


def install(app: FastAPI) -> None:
    """Send this app's errors as problem documents, and describe them that way in its spec."""
    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unexpected_error)
    generate: Callable[[], dict[str, Any]] = app.openapi

    def openapi() -> dict[str, Any]:
        """The app's spec with every error response described as a problem document."""
        if app.openapi_schema is None:
            app.openapi_schema = _as_problem_references(generate())
        return app.openapi_schema

    app.openapi = openapi
