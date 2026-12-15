"""Spans and metrics reach a real OTLP/HTTP endpoint; a failing or hung collector never hurts a request."""

import asyncio
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from img_classifier_api.telemetry import Telemetry, TelemetrySettings, install_telemetry

pytestmark = pytest.mark.integration

_SERVICE = "img-classifier-api"
_REQUEST_BUDGET_SECONDS = 2.0
# The exporter timeout is 5 s; the library default of 10 s must not be what bounds a hung collector.
_SHUTDOWN_BUDGET_SECONDS = 8.0
_CONCURRENT_REQUESTS = 200


@dataclass
class _Collector:
    """A stand-in OTLP endpoint: records what is posted, optionally failing or hanging."""

    status: int = 200
    hang: threading.Event | None = None
    paths: list[str] = field(default_factory=list)
    bodies: list[bytes] = field(default_factory=list)
    received: threading.Event = field(default_factory=threading.Event)
    url: str = ""


@contextmanager
def _collector(status: int = 200, hang: bool = False) -> Iterator[_Collector]:
    """Serve OTLP posts on a free local port until the block ends."""
    state = _Collector(status=status, hang=threading.Event() if hang else None)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            state.bodies.append(self.rfile.read(length))
            state.paths.append(self.path)
            state.received.set()
            if state.hang is not None:
                state.hang.wait()
            self.send_response(state.status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            """Keep test output quiet."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    state.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state
    finally:
        if state.hang is not None:
            state.hang.set()
        server.shutdown()
        server.server_close()
        thread.join()


def _app(endpoint: str | None) -> tuple[FastAPI, Telemetry]:
    """A one-route app instrumented against ``endpoint``."""
    app = FastAPI()

    @app.get("/items/{item_id}")
    async def item(item_id: str) -> dict[str, str]:
        return {"id": item_id}

    telemetry = install_telemetry(app, TelemetrySettings(endpoint, _SERVICE))
    return app, telemetry


def test_spans_and_metrics_are_posted_to_the_collector() -> None:
    with _collector() as collector:
        app, telemetry = _app(collector.url)
        assert TestClient(app).get("/items/7").status_code == 200
        assert telemetry.force_flush()
        telemetry.shutdown()
    assert "/v1/traces" in collector.paths
    assert "/v1/metrics" in collector.paths
    traces = b"".join(
        body for path, body in zip(collector.paths, collector.bodies) if path == "/v1/traces"
    )
    assert b"GET /items/{item_id}" in traces
    assert _SERVICE.encode() in traces


def test_a_trailing_slash_on_the_endpoint_does_not_double_the_path() -> None:
    with _collector() as collector:
        app, telemetry = _app(collector.url + "/otelX/")  # behind a gateway path
        TestClient(app).get("/items/7")
        telemetry.shutdown()
    assert set(collector.paths) == {"/otelX/v1/traces", "/otelX/v1/metrics"}


def test_shutdown_exports_what_is_pending() -> None:
    with _collector() as collector:
        app, telemetry = _app(collector.url)
        TestClient(app).get("/items/7")
        telemetry.shutdown()
    assert "/v1/traces" in collector.paths


def test_without_an_endpoint_nothing_is_exported_and_requests_work() -> None:
    app, telemetry = _app(None)
    assert TestClient(app).get("/items/7").status_code == 200
    assert telemetry.force_flush()
    telemetry.shutdown()


def test_a_collector_that_is_down_does_not_fail_or_slow_requests() -> None:
    with _collector() as collector:
        dead = collector.url
    app, telemetry = _app(dead)  # the port is closed now
    client = TestClient(app)
    started = time.perf_counter()
    statuses = [client.get("/items/7").status_code for _ in range(20)]
    elapsed = time.perf_counter() - started
    assert statuses == [200] * 20
    assert elapsed < _REQUEST_BUDGET_SECONDS
    telemetry.force_flush()  # a failed export is dropped, never raised
    telemetry.shutdown()


def test_a_collector_that_rejects_posts_does_not_fail_requests() -> None:
    with _collector(status=503) as collector:
        app, telemetry = _app(collector.url)
        assert TestClient(app).get("/items/7").status_code == 200
        telemetry.force_flush()
        telemetry.shutdown()
    assert collector.received.is_set()


def test_a_collector_that_hangs_does_not_slow_requests() -> None:
    with _collector(hang=True) as collector:
        app, telemetry = _app(collector.url)
        client = TestClient(app)
        client.get("/items/7")
        telemetry.tracer_provider.force_flush(timeout_millis=1)  # push the span toward the hang
        assert collector.received.wait(timeout=10)
        started = time.perf_counter()
        statuses = [client.get("/items/7").status_code for _ in range(20)]
        elapsed = time.perf_counter() - started
        assert statuses == [200] * 20
        assert elapsed < _REQUEST_BUDGET_SECONDS
        assert collector.hang is not None
        collector.hang.set()
        telemetry.shutdown()


@pytest.mark.parametrize("signal", ["traces", "metrics"])
def test_shutdown_against_a_hung_collector_gives_up_within_the_export_timeout(
    signal: str,
) -> None:
    with _collector(hang=True) as collector:
        app, telemetry = _app(collector.url)
        TestClient(app).get("/items/7")
        provider = telemetry.tracer_provider if signal == "traces" else telemetry.meter_provider
        started = time.perf_counter()
        provider.shutdown()
        elapsed = time.perf_counter() - started
        assert collector.hang is not None
        collector.hang.set()
        telemetry.shutdown()
    assert elapsed < _SHUTDOWN_BUDGET_SECONDS


async def test_concurrent_requests_are_each_counted_once() -> None:
    reader = InMemoryMetricReader()
    app = FastAPI()

    @app.get("/items/{item_id}")
    async def item(item_id: str) -> dict[str, str]:
        await asyncio.sleep(0)
        return {"id": item_id}

    install_telemetry(app, TelemetrySettings(None, _SERVICE), metric_readers=(reader,))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        responses = await asyncio.gather(
            *(client.get(f"/items/{n}") for n in range(_CONCURRENT_REQUESTS))
        )
    assert {r.status_code for r in responses} == {200}
    data = reader.get_metrics_data()
    assert data is not None
    counts = {
        metric.name: sum(
            getattr(p, "count", getattr(p, "value", 0)) for p in metric.data.data_points
        )
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
    }
    assert counts["http.server.duration"] == _CONCURRENT_REQUESTS
    assert counts["http.server.active_requests"] == 0
