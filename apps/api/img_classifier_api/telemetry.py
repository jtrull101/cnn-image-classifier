"""OpenTelemetry traces and metrics for every request, exported over OTLP when a collector is set.

Export is opt-in: with no ``OTEL_EXPORTER_OTLP_ENDPOINT`` the providers still run, so every request
has a trace id for the logs, but nothing leaves the process. Spans and metrics are exported in the
background, so a slow or dead collector never delays a request.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import FastAPI
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span
from starlette.datastructures import URL
from starlette.types import Scope

ENDPOINT_VARIABLE = "OTEL_EXPORTER_OTLP_ENDPOINT"
_SERVICE_NAME_VARIABLE = "OTEL_SERVICE_NAME"
_DEFAULT_SERVICE_NAME = "img-classifier-api"
_SERVICE_VERSION = "0.2.0"
# Liveness probes would otherwise be most of the traffic.
_UNTRACED_PATHS = "health"
_HTTP_SCHEMES = frozenset({"http", "https"})
# An exporter gives up after this long, so a hung collector delays only shutdown, never a request.
_EXPORT_TIMEOUT_SECONDS = 5
_TRACES_PATH = "/v1/traces"
_METRICS_PATH = "/v1/metrics"


class TelemetryConfigurationError(ValueError):
    """The telemetry settings are invalid."""


@dataclass(frozen=True)
class TelemetrySettings:
    """Where telemetry goes, and the service name it carries."""

    otlp_endpoint: str | None
    service_name: str


def load_telemetry_settings(env: Mapping[str, str]) -> TelemetrySettings:
    """Read the standard OpenTelemetry variables; a bad endpoint fails at startup."""
    endpoint = env.get(ENDPOINT_VARIABLE, "").strip() or None
    if endpoint is not None and urlsplit(endpoint).scheme not in _HTTP_SCHEMES:
        raise TelemetryConfigurationError(f"{ENDPOINT_VARIABLE} must be an http:// or https:// URL")
    name = env.get(_SERVICE_NAME_VARIABLE, "").strip() or _DEFAULT_SERVICE_NAME
    return TelemetrySettings(otlp_endpoint=endpoint, service_name=name)


def _record_url_without_query(span: Span, scope: Scope) -> None:
    """Replace the span's URL with one that has no query string, which can carry a token."""
    if not span.is_recording():
        return
    url = URL(scope=scope)
    span.set_attribute("http.url", f"{url.scheme}://{url.netloc}{url.path}")


@dataclass(frozen=True)
class Telemetry:
    """The providers behind an instrumented app, so they can be flushed and shut down."""

    tracer_provider: TracerProvider
    meter_provider: MeterProvider

    def force_flush(self) -> bool:
        """Try to export everything pending now; False only when the flush itself timed out.

        An export the collector refuses is dropped and logged, not raised.
        """
        traces = self.tracer_provider.force_flush()
        metrics = self.meter_provider.force_flush()
        return traces and metrics

    def shutdown(self) -> None:
        """Export what is pending, then stop the exporters."""
        self.tracer_provider.shutdown()
        self.meter_provider.shutdown()


def install_telemetry(
    app: FastAPI,
    settings: TelemetrySettings,
    span_processors: Sequence[SpanProcessor] = (),
    metric_readers: Sequence[MetricReader] = (),
) -> Telemetry:
    """Trace and measure ``app``; the extra processors and readers are for tests."""
    resource = Resource.create(
        {"service.name": settings.service_name, "service.version": _SERVICE_VERSION}
    )
    tracer_provider = TracerProvider(resource=resource)
    readers = list(metric_readers)
    for processor in span_processors:
        tracer_provider.add_span_processor(processor)
    if settings.otlp_endpoint is not None:
        base = settings.otlp_endpoint.rstrip("/")
        tracer_provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(endpoint=base + _TRACES_PATH, timeout=_EXPORT_TIMEOUT_SECONDS)
            )
        )
        readers.append(
            PeriodicExportingMetricReader(
                OTLPMetricExporter(endpoint=base + _METRICS_PATH, timeout=_EXPORT_TIMEOUT_SECONDS)
            )
        )
    meter_provider = MeterProvider(resource=resource, metric_readers=readers)
    FastAPIInstrumentor.instrument_app(
        app,
        server_request_hook=_record_url_without_query,
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        excluded_urls=_UNTRACED_PATHS,
        exclude_spans=["receive", "send"],
    )
    return Telemetry(tracer_provider=tracer_provider, meter_provider=meter_provider)
