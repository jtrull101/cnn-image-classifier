"""Requests become traces and metrics; the trace id agrees with the logs and the response header."""

import asyncio
import importlib
import json
import logging

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from img_classifier_api.logging_setup import TRACE_HEADER, TraceMiddleware, configure_logging
from img_classifier_api.telemetry import (
    Telemetry,
    TelemetryConfigurationError,
    TelemetrySettings,
    install_telemetry,
    load_telemetry_settings,
)

pytestmark = pytest.mark.unit

_TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
_TRACEPARENT = f"00-{_TRACE_ID}-00f067aa0ba902b7-01"
_SETTINGS = TelemetrySettings(otlp_endpoint=None, service_name="img-classifier-api")


class _Rig:
    """An app with telemetry installed and in-memory readers for what it produces."""

    def __init__(self) -> None:
        self.spans = InMemorySpanExporter()
        self.metrics = InMemoryMetricReader()
        self.app = FastAPI()
        self.app.add_middleware(TraceMiddleware)

        @self.app.get("/items/{item_id}")
        async def item(item_id: str) -> dict[str, str]:
            logging.getLogger("demo.handler").warning("in handler")
            return {"id": item_id}

        @self.app.post("/upload")
        async def upload(body: dict[str, str]) -> dict[str, str]:
            return body

        @self.app.get("/boom")
        async def boom() -> None:
            raise HTTPException(status_code=503, detail="down")

        @self.app.get("/health")
        async def health() -> dict[str, str]:
            return {}

        install_telemetry(
            self.app,
            _SETTINGS,
            span_processors=(SimpleSpanProcessor(self.spans),),
            metric_readers=(self.metrics,),
        )
        self.client = TestClient(self.app)

    def finished(self) -> tuple[ReadableSpan, ...]:
        """The spans finished so far."""
        return self.spans.get_finished_spans()

    def metric_points(self, name: str) -> list[tuple[dict[str, object], object]]:
        """The (attributes, data point) pairs of the metric called ``name``."""
        data = self.metrics.get_metrics_data()
        found = []
        for resource in data.resource_metrics if data else ():
            for scope in resource.scope_metrics:
                for metric in scope.metrics:
                    if metric.name == name:
                        found += [(dict(p.attributes), p) for p in metric.data.data_points]
        return found


def test_a_request_is_one_server_span_named_after_its_route() -> None:
    rig = _Rig()
    rig.client.get("/items/7")
    (span,) = rig.finished()
    assert span.name == "GET /items/{item_id}"
    assert span.attributes is not None
    assert span.attributes["http.status_code"] == 200


def test_the_span_resource_names_the_service() -> None:
    rig = _Rig()
    rig.client.get("/items/7")
    assert rig.finished()[0].resource.attributes["service.name"] == "img-classifier-api"


def test_an_inbound_traceparent_continues_the_callers_trace() -> None:
    rig = _Rig()
    response = rig.client.get("/items/1", headers={"traceparent": _TRACEPARENT})
    (span,) = rig.finished()
    assert format(span.context.trace_id, "032x") == _TRACE_ID
    assert span.parent is not None
    assert response.headers[TRACE_HEADER] == _TRACE_ID


def test_the_response_header_and_the_log_line_carry_the_spans_trace_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()
    rig = _Rig()
    response = rig.client.get("/items/1")
    (span,) = rig.finished()
    expected = format(span.context.trace_id, "032x")
    assert response.headers[TRACE_HEADER] == expected
    lines = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line]
    handler_line = next(line for line in lines if line["logger"] == "demo.handler")
    assert handler_line["trace_id"] == expected


def test_a_server_error_marks_the_span_and_the_metric() -> None:
    rig = _Rig()
    rig.client.get("/boom")
    (span,) = rig.finished()
    assert span.status.status_code.name == "ERROR"
    statuses = [a.get("http.status_code") for a, _ in rig.metric_points("http.server.duration")]
    assert 503 in statuses


def test_request_duration_counts_every_request_for_throughput() -> None:
    rig = _Rig()
    for _ in range(3):
        rig.client.get("/items/1")
    points = rig.metric_points("http.server.duration")
    assert sum(p.count for _, p in points) == 3


def test_active_requests_return_to_zero_for_saturation() -> None:
    rig = _Rig()
    rig.client.get("/items/1")
    points = rig.metric_points("http.server.active_requests")
    assert points
    assert sum(p.value for _, p in points) == 0


def test_the_query_string_is_not_recorded_on_the_span() -> None:
    rig = _Rig()
    rig.client.get("/items/1?token=s3cret")
    (span,) = rig.finished()
    recorded = json.dumps(dict(span.attributes or {}), default=str)
    assert "s3cret" not in recorded
    assert (span.attributes or {})["http.url"] == "http://testserver/items/1"


def test_health_probes_are_not_traced() -> None:
    rig = _Rig()
    rig.client.get("/health")
    assert rig.finished() == ()


def test_spans_for_receive_and_send_are_not_recorded() -> None:
    rig = _Rig()
    rig.client.post("/upload", json={"a": "b"})  # a body makes the app call receive
    assert [s.name for s in rig.finished()] == ["POST /upload"]


def test_the_span_url_survives_a_request_with_no_host_header() -> None:
    rig = _Rig()
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/items/1",
        "raw_path": b"/items/1",
        "query_string": b"token=s3cret",
        "root_path": "",
        "headers": [],
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 1),
    }

    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: object) -> None:
        return None

    asyncio.run(rig.app(scope, receive, send))
    (span,) = rig.finished()
    assert (span.attributes or {})["http.url"] == "http://testserver/items/1"


def test_the_resource_carries_the_service_version_on_spans_and_metrics() -> None:
    rig = _Rig()
    rig.client.get("/items/1")
    assert rig.finished()[0].resource.attributes["service.version"] == "0.2.0"
    data = rig.metrics.get_metrics_data()
    assert data is not None
    attributes = data.resource_metrics[0].resource.attributes
    assert (attributes["service.name"], attributes["service.version"]) == (
        "img-classifier-api",
        "0.2.0",
    )


class _FlushesAs(TracerProvider):
    """A tracer provider whose flush reports a fixed result."""

    def __init__(self, result: bool) -> None:
        super().__init__()
        self._result = result

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._result


class _MeterFlushesAs(MeterProvider):
    """A meter provider whose flush reports a fixed result."""

    def __init__(self, result: bool) -> None:
        super().__init__()
        self._result = result

    def force_flush(self, timeout_millis: float = 10_000) -> bool:
        return self._result


@pytest.mark.parametrize(
    ("traces", "metrics", "expected"),
    [
        pytest.param(True, True, True, id="both-flushed"),
        pytest.param(False, True, False, id="traces-timed-out"),
        pytest.param(True, False, False, id="metrics-timed-out"),
        pytest.param(False, False, False, id="both-timed-out"),
    ],
)
def test_a_flush_succeeds_only_when_traces_and_metrics_both_flush(
    traces: bool, metrics: bool, expected: bool
) -> None:
    telemetry = Telemetry(_FlushesAs(traces), _MeterFlushesAs(metrics))
    assert telemetry.force_flush() is expected


@pytest.mark.parametrize(
    ("env", "endpoint"),
    [
        pytest.param({}, None, id="unset-exports-nothing"),
        pytest.param({"OTEL_EXPORTER_OTLP_ENDPOINT": "  "}, None, id="blank-exports-nothing"),
        pytest.param(
            {"OTEL_EXPORTER_OTLP_ENDPOINT": "https://otel.example:4318"},
            "https://otel.example:4318",
            id="https",
        ),
        pytest.param(
            {"OTEL_EXPORTER_OTLP_ENDPOINT": " http://collector:4318 "},
            "http://collector:4318",
            id="http-trimmed",
        ),
    ],
)
def test_the_endpoint_comes_from_the_standard_variable(
    env: dict[str, str], endpoint: str | None
) -> None:
    assert load_telemetry_settings(env).otlp_endpoint == endpoint


@pytest.mark.parametrize("value", ["collector:4318", "ftp://collector", "file:///x"])
def test_an_endpoint_that_is_not_http_is_refused_at_startup(value: str) -> None:
    with pytest.raises(TelemetryConfigurationError, match="OTEL_EXPORTER_OTLP_ENDPOINT"):
        load_telemetry_settings({"OTEL_EXPORTER_OTLP_ENDPOINT": value})


def test_the_service_name_defaults_and_can_be_set() -> None:
    assert load_telemetry_settings({}).service_name == "img-classifier-api"
    assert load_telemetry_settings({"OTEL_SERVICE_NAME": "classifier-b"}).service_name == (
        "classifier-b"
    )


def test_the_real_app_is_traced_by_route_template() -> None:
    app_module = importlib.import_module("img_classifier_api.app")  # the package also exports `app`

    spans = InMemorySpanExporter()
    app_module.telemetry.tracer_provider.add_span_processor(SimpleSpanProcessor(spans))
    response = TestClient(app_module.app).get("/api/v1/models")
    names = [s.name for s in spans.get_finished_spans()]
    assert names == ["GET /api/v1/models"]
    assert response.headers[TRACE_HEADER] == format(
        spans.get_finished_spans()[0].context.trace_id, "032x"
    )


def test_the_apps_shutdown_flushes_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    app_module = importlib.import_module("img_classifier_api.app")  # the package also exports `app`

    calls: list[str] = []

    class _Recorder:
        def shutdown(self) -> None:
            calls.append("shutdown")

    monkeypatch.setattr(app_module, "telemetry", _Recorder())
    with TestClient(app_module.app):
        assert calls == []
    assert calls == ["shutdown"]
