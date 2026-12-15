# 18. Export OpenTelemetry traces and metrics over OTLP

Date: 2026-12-15

## Status

Accepted. Builds on ADR 15 (JSON logs with a trace id).

## Context

ADR 15 gave every request a trace id in the logs but left traces and metrics for later. Nothing
measured latency, error rate, throughput or saturation, and a trace could not be followed into a
collector.

## Decision

- `telemetry.py` instruments the FastAPI app with `opentelemetry-instrumentation-fastapi`, using an
  SDK `TracerProvider` and `MeterProvider` built per app, not global ones.
- Each request is one server span named after its route template (`GET /api/v1/models/{name}`), and
  feeds `http.server.duration` (latency; its count is throughput; the status code attribute gives the
  error rate) and `http.server.active_requests` (saturation). `/health` is not traced, and the
  per-message receive and send spans are off.
- Export is opt-in. When `OTEL_EXPORTER_OTLP_ENDPOINT` is an `http://` or `https://` URL, spans and
  metrics go to `<endpoint>/v1/traces` and `<endpoint>/v1/metrics` over OTLP/HTTP, in the background,
  with a 5 s timeout, so a slow or dead collector never delays a request. Without it nothing leaves
  the process. `OTEL_SERVICE_NAME` renames the service. Shutdown flushes what is pending.
- `TraceMiddleware` takes the trace id from the active span, so the log lines, the `X-Trace-Id`
  header and the exported spans agree. The OpenTelemetry instrumentation applies the W3C
  `traceparent` rules; the middleware's own parser stays as the fallback when no span is active.
- The instrumentation records `http.url` with the query string, which can carry a token, so a hook
  replaces it with scheme, host and path.
- `opentelemetry-sdk` and the OTLP exporter are held at 1.45.3 (instrumentation 0.66b3): FastAPI 0.165
  imports `opentelemetry._logs`, which 1.46 deprecates, and a warning fails the tests.

## Consequences

- Run any OTLP collector and set the endpoint; no collector is bundled in Compose.
- Not covered: context propagation on outbound calls (the only one is the JWKS fetch), logs over
  OTLP, and custom business metrics.
- Moving to 1.46 or later needs FastAPI to stop importing the deprecated module.
