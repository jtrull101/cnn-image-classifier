"""Every log line is one JSON object that carries the trace id of the request that caused it."""

import asyncio
import json
import logging
import re
import sys
from pathlib import Path

import pytest
from fastapi import BackgroundTasks, FastAPI
from fastapi.testclient import TestClient
from httpx import URL, ASGITransport, AsyncClient, MockTransport, Response
from starlette.types import Receive, Scope, Send

from img_classifier_api.logging_setup import (
    TRACE_HEADER,
    JsonFormatter,
    TraceMiddleware,
    configure_logging,
    trace_id_var,
)

pytestmark = pytest.mark.unit

_TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
_TRACEPARENT = f"00-{_TRACE_ID}-00f067aa0ba902b7-01"
_HEX32 = re.compile(r"[0-9a-f]{32}")
_SECRET = "s3cr3t-token-value"


def _record(message: str = "hello", **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("demo", logging.WARNING, __file__, 1, message, (), None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def _line(record: logging.LogRecord) -> dict[str, object]:
    return json.loads(JsonFormatter().format(record))


def test_a_line_is_json_with_time_level_logger_and_message() -> None:
    line = _line(_record("hello"))
    assert (line["level"], line["logger"], line["message"]) == ("WARNING", "demo", "hello")
    assert str(line["timestamp"]).endswith("+00:00")


def test_a_line_has_no_trace_id_outside_a_request() -> None:
    assert _line(_record())["trace_id"] is None


def test_a_line_carries_the_current_trace_id() -> None:
    token = trace_id_var.set(_TRACE_ID)
    try:
        assert _line(_record())["trace_id"] == _TRACE_ID
    finally:
        trace_id_var.reset(token)


def test_message_arguments_are_formatted_into_the_message() -> None:
    record = logging.LogRecord("demo", logging.INFO, __file__, 1, "%s has %d", ("x", 3), None)
    assert _line(record)["message"] == "x has 3"


def test_an_exception_is_written_into_the_exception_field() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.LogRecord("demo", logging.ERROR, __file__, 1, "failed", (), None)
        record.exc_info = sys.exc_info()
    line = _line(record)
    assert "ValueError: boom" in str(line["exception"])
    assert "\n" not in JsonFormatter().format(record)


def test_a_message_with_newlines_stays_on_one_line() -> None:
    assert "\n" not in JsonFormatter().format(_record("a\nb"))


def _app(seen: list[str | None]) -> FastAPI:
    app = FastAPI()
    app.add_middleware(TraceMiddleware)
    log = logging.getLogger("demo.handler")

    @app.get("/work")
    async def work() -> dict[str, str | None]:
        seen.append(trace_id_var.get())
        log.warning("in handler")
        return {"trace_id": trace_id_var.get()}

    @app.get("/background")
    async def background(tasks: BackgroundTasks) -> dict[str, str]:
        tasks.add_task(lambda: seen.append(trace_id_var.get()))
        return {}

    @app.get("/slow")
    async def slow(name: str) -> dict[str, str | None]:
        await asyncio.to_thread(trace_id_var.get)
        return {"name": name, "trace_id": trace_id_var.get()}

    return app


def test_a_request_without_a_trace_gets_a_new_one_in_the_response_header() -> None:
    seen: list[str | None] = []
    response = TestClient(_app(seen)).get("/work")
    assert _HEX32.fullmatch(response.headers[TRACE_HEADER])
    assert seen == [response.headers[TRACE_HEADER]]


def test_two_requests_get_different_traces() -> None:
    client = TestClient(_app([]))
    assert client.get("/work").headers[TRACE_HEADER] != client.get("/work").headers[TRACE_HEADER]


def test_a_valid_traceparent_sets_the_trace_id() -> None:
    seen: list[str | None] = []
    response = TestClient(_app(seen)).get("/work", headers={"traceparent": _TRACEPARENT})
    assert response.headers[TRACE_HEADER] == _TRACE_ID
    assert seen == [_TRACE_ID]


@pytest.mark.parametrize(
    "header",
    [
        pytest.param("garbage", id="not-a-traceparent"),
        pytest.param(f"00-{_TRACE_ID}-0000000000000000-01", id="all-zero-parent-id"),
        pytest.param(f"00-{'0' * 32}-00f067aa0ba902b7-01", id="all-zero-trace-id"),
        pytest.param(f"00-{_TRACE_ID.upper()}-00f067aa0ba902b7-01", id="upper-case"),
        pytest.param(f"00-{_TRACE_ID[:-1]}-00f067aa0ba902b7-01", id="short-trace-id"),
        pytest.param(f"ff-{_TRACE_ID}-00f067aa0ba902b7-01", id="version-ff"),
        pytest.param("00-" + "a" * 5000, id="oversized"),
    ],
)
def test_a_malformed_traceparent_is_ignored_and_a_new_trace_is_made(header: str) -> None:
    response = TestClient(_app([])).get("/work", headers={"traceparent": header})
    trace = response.headers[TRACE_HEADER]
    assert _HEX32.fullmatch(trace)
    assert trace not in {_TRACE_ID, "0" * 32}


def test_a_background_task_logs_under_the_trace_of_its_request() -> None:
    seen: list[str | None] = []
    response = TestClient(_app(seen)).get("/background")
    assert seen == [response.headers[TRACE_HEADER]]


def test_the_trace_does_not_leak_out_of_the_request() -> None:
    TestClient(_app([])).get("/work")
    assert trace_id_var.get() is None


async def test_concurrent_requests_each_keep_their_own_trace() -> None:
    app = _app([])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        responses = await asyncio.gather(
            *(
                client.get("/slow", params={"name": str(n)}, headers={"traceparent": _tp(n)})
                for n in range(1, 21)
            )
        )
    assert [r.json()["trace_id"] for r in responses] == [f"{n:032x}" for n in range(1, 21)]


def _tp(n: int) -> str:
    return f"00-{n:032x}-00f067aa0ba902b7-01"


def test_each_request_writes_one_access_line_without_the_query_string(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="img_classifier_api.access"):
        TestClient(_app([])).get("/slow", params={"name": _SECRET})
    lines = [r for r in caplog.records if r.name == "img_classifier_api.access"]
    assert len(lines) == 1
    record = lines[0]
    assert (record.__dict__["method"], record.__dict__["path"], record.__dict__["status"]) == (
        "GET",
        "/slow",
        200,
    )
    assert _SECRET not in JsonFormatter().format(record)
    assert isinstance(record.__dict__["duration_ms"], float)


def test_extra_fields_of_a_record_are_written_to_the_line() -> None:
    line = _line(_record(method="GET", status=200))
    assert (line["method"], line["status"]) == ("GET", 200)


def test_configure_logging_is_idempotent_and_routes_uvicorn_through_the_root() -> None:
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        configure_logging()
        configure_logging()
        ours = [h for h in root.handlers if isinstance(h.formatter, JsonFormatter)]
        assert len(ours) == 1
        for name in ("uvicorn", "uvicorn.error"):
            logger = logging.getLogger(name)
            assert logger.handlers == []
            assert logger.propagate
    finally:
        root.handlers[:] = before


def test_a_value_that_is_not_json_is_written_as_text() -> None:
    line = _line(_record(path=Path("/tmp/x")))
    assert line["path"] == "/tmp/x"


def test_the_access_line_has_its_message_and_the_duration_in_milliseconds(
    caplog: pytest.LogCaptureFixture,
) -> None:
    ticks = iter([10.0, 11.5])
    app = FastAPI()
    app.add_middleware(TraceMiddleware, clock=lambda: next(ticks))

    @app.get("/x")
    async def handler() -> dict[str, str]:
        return {}

    with caplog.at_level(logging.INFO, logger="img_classifier_api.access"):
        TestClient(app).get("/x")
    record = next(r for r in caplog.records if r.name == "img_classifier_api.access")
    assert (record.getMessage(), record.__dict__["duration_ms"]) == ("request", 1500.0)


def test_a_request_that_fails_before_a_response_is_logged_as_500_and_the_trace_is_cleared(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = FastAPI()
    app.add_middleware(TraceMiddleware)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("boom")

    with caplog.at_level(logging.INFO, logger="img_classifier_api.access"):
        TestClient(app, raise_server_exceptions=False).get("/boom")
    record = next(r for r in caplog.records if r.name == "img_classifier_api.access")
    assert record.__dict__["status"] == 500
    assert trace_id_var.get() is None


async def test_a_response_that_starts_without_a_header_list_still_gets_the_trace_header() -> None:
    sent: list[dict[str, object]] = []

    async def bare(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 204})
        await send({"type": "http.response.body", "body": b""})

    async def collect(message: dict[str, object]) -> None:
        sent.append(message)

    async def receive() -> dict[str, object]:
        return {"type": "http.request"}

    scope = {"type": "http", "method": "GET", "path": "/", "headers": []}
    await TraceMiddleware(bare)(scope, receive, collect)
    headers = dict(sent[0]["headers"])
    assert _HEX32.fullmatch(headers[b"x-trace-id"].decode())


async def test_a_non_http_scope_passes_through_untouched() -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    await TraceMiddleware(inner)({"type": "websocket"}, _no_receive, _no_send)
    assert seen == ["websocket"]


async def _no_receive() -> dict[str, object]:
    return {}


async def _no_send(message: dict[str, object]) -> None:
    return None


@pytest.mark.parametrize("status", [200, 403])
async def test_outbound_signed_url_logs(caplog: pytest.LogCaptureFixture, status: int) -> None:
    """Keep the HTTP outcome while removing credentials from actual HTTPX log records."""
    configure_logging()
    with caplog.at_level(logging.INFO, logger="httpx"):
        async with AsyncClient(transport=MockTransport(lambda _: Response(status))) as client:
            await client.get(f"https://example.com/archive.zip?sig={_SECRET}#fragment")
    record = next(item for item in caplog.records if item.name == "httpx")
    assert record.args == ()
    rendered = JsonFormatter().format(record)
    assert _SECRET not in logging.Formatter().format(record)
    assert _SECRET not in rendered
    assert "fragment" not in rendered
    assert "/archive.zip" in rendered
    assert str(status) in rendered


def test_named_log_parameters_keep_their_mapping() -> None:
    """Formatting a mapping must not replace its names with positional arguments."""
    record = logging.LogRecord(
        "demo", logging.INFO, __file__, 1, "%(count)d", ({"count": 3},), None
    )
    assert _line(record)["message"] == "3"


def test_formatter_sanitizes_direct_url_arguments() -> None:
    """A URL reaching the formatter outside HTTPX must still omit its credentials."""
    url = URL(f"https://example.com/data?sig={_SECRET}")
    record = logging.LogRecord("demo", logging.INFO, __file__, 1, "%s %s", ("GET", url), None)
    assert _line(record)["message"] == "GET /data"


def test_new_httpx_logger_is_protected_before_propagation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Recreate startup without inheriting filters installed by earlier application imports."""
    outbound = logging.Manager(logging.root).getLogger("httpx")
    get_logger = logging.getLogger

    def lookup(name: str | None = None) -> logging.Logger:
        """Isolate the outbound logger while preserving the other application loggers."""
        return outbound if name == outbound.name else get_logger(name)

    monkeypatch.setattr(logging, "getLogger", lookup)
    configure_logging()
    configure_logging()
    assert len(outbound.filters) == 1
    url = URL(f"https://example.com/data?sig={_SECRET}")
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, "%s %s", ("GET", url), None)
    assert outbound.filter(record)
    assert record.args == ()
    assert record.getMessage() == "GET /data"
