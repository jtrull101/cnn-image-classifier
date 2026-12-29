"""Structured JSON logs with a trace id on every line.

A request gets a trace id from a valid W3C ``traceparent`` header, or a new one. The id lives in a
context variable, so it follows the request into background tasks and worker threads, and it is
returned in the ``X-Trace-Id`` response header so a client can quote it. Only the path is logged,
never the query string or headers, which can hold tokens.
"""

import json
import logging
import re
import time
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from datetime import UTC, datetime

from httpx import URL
from opentelemetry import trace
from starlette.types import ASGIApp, Message, Receive, Scope, Send

TRACE_HEADER = "X-Trace-Id"

trace_id_var: ContextVar[str | None] = ContextVar("trace_id", default=None)

_TRACEPARENT = re.compile(rb"00-(?P<trace>[0-9a-f]{32})-(?P<parent>[0-9a-f]{16})-[0-9a-f]{2}")
_NO_TRACE = b"0" * 32
_NO_PARENT = b"0" * 16
_MS_PER_SECOND = 1000
_ACCESS_LOGGER = "img_classifier_api.access"
# uvicorn.access is left alone: ``--no-access-log`` turns it off, and the middleware logs requests.
_UVICORN_LOGGERS = ("uvicorn", "uvicorn.error")
# Attributes every LogRecord has; anything else was passed with ``extra=`` and is written out.
_STANDARD_FIELDS = frozenset(
    set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime", "taskName"}
)

access_log = logging.getLogger(_ACCESS_LOGGER)


def _safe_message(record: logging.LogRecord) -> str:
    """Render HTTPX URL arguments as paths before interpolation can expose signed queries."""
    if isinstance(record.args, tuple) and record.args:
        return str(record.msg) % tuple(
            value.path if isinstance(value, URL) else value for value in record.args
        )
    return record.getMessage()


def _protect_httpx_record(record: logging.LogRecord) -> bool:
    """Remove sensitive URL arguments before any local or inherited handler sees the record."""
    record.msg = _safe_message(record)
    record.args = ()
    return True


def _active_trace_id() -> str | None:
    """Return the trace shared by the current transport span and its child tasks."""
    span_context = trace.get_current_span().get_span_context()
    if span_context.is_valid:
        return format(span_context.trace_id, "032x")
    return None


class JsonFormatter(logging.Formatter):
    """Writes each record as one JSON object on one line."""

    def format(self, record: logging.LogRecord) -> str:
        """The record as JSON, with the current trace id and any ``extra`` fields."""
        line: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _safe_message(record),
            "trace_id": _active_trace_id() or trace_id_var.get(),
        }
        line.update(
            {key: value for key, value in record.__dict__.items() if key not in _STANDARD_FIELDS}
        )
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


def configure_logging() -> None:
    """Send every log, uvicorn's included, to stderr as JSON; safe to call again."""
    logging.getLogger("httpx").addFilter(_protect_httpx_record)
    root = logging.getLogger()
    root.handlers[:] = [h for h in root.handlers if not isinstance(h.formatter, JsonFormatter)]
    handler = logging.StreamHandler()  # writes to stderr
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    # uvicorn installs plain-text handlers of its own; route its lines through ours instead.
    for name in _UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True


def _trace_from(scope: Scope) -> str:
    """The trace id of the active span, else of a valid ``traceparent`` header, else a new one.

    An active span (see telemetry.py) already applied the W3C rules, so its id is the one the
    exported spans carry. ASGI header names are lower-case bytes, so they are compared as they come.
    """
    if active := _active_trace_id():
        return active
    for name, value in scope["headers"]:
        if name == b"traceparent":
            match = _TRACEPARENT.fullmatch(value)
            if match and match["trace"] != _NO_TRACE and match["parent"] != _NO_PARENT:
                return match["trace"].decode()
    return uuid.uuid4().hex


class TraceMiddleware:
    """Sets the trace id for each HTTP request and writes one access line when it ends."""

    def __init__(self, app: ASGIApp, clock: Callable[[], float] = time.perf_counter) -> None:
        self.app = app
        self._clock = clock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Run the request under its trace id."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        trace_id = _trace_from(scope)
        token = trace_id_var.set(trace_id)
        started = self._clock()
        status = 500

        async def send_with_trace(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).append(
                    (TRACE_HEADER.lower().encode(), trace_id.encode())
                )
            await send(message)

        try:
            await self.app(scope, receive, send_with_trace)
        finally:
            access_log.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "duration_ms": (self._clock() - started) * _MS_PER_SECOND,
                },
            )
            trace_id_var.reset(token)
