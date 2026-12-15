# OpenTelemetry traces and metrics

## Goal

Every request is a trace and feeds latency, error, throughput and saturation metrics, exported over
OTLP when a collector is configured. The trace id in the logs, in `X-Trace-Id` and in the exported
spans is the same id.

## Approach

- `telemetry.py`: `load_telemetry_settings(env)` (frozen) and `install_telemetry(app, settings)`.
  It builds a `TracerProvider` and `MeterProvider` (resource `service.name`, `service.version`) and
  instruments the FastAPI app with `opentelemetry-instrumentation-fastapi`, passing the providers
  explicitly instead of setting globals, so tests use in-memory exporters.
- Export is opt-in: only when the standard `OTEL_EXPORTER_OTLP_ENDPOINT` is set (http or https). The
  batch span processor and periodic metric reader export in the background, so a slow or dead
  collector never blocks a request; the exporter timeout is bounded.
- `TraceMiddleware` adopts the trace id of the current span, so logs, the response header and spans agree.
  Its own `traceparent` parsing stays as the fallback when no span is active.
- Spans and metrics use the instrumentation's route template (low cardinality), never the query string.
  `/health` is excluded so probes do not flood the backend.
- Metrics from the instrumentation: request duration histogram (latency, count = throughput, status
  attribute = errors) and active requests (saturation).

## Steps

- [x] Tests first: unit (in-memory), integration (real OTLP exporter to a local stub collector), chaos (collector down), stress (concurrent requests)
- [x] `telemetry.py`, wired in `app.py`, `TraceMiddleware` adoption
- [x] Add to the mutation scope
- [x] ADR 18, `docs/`, `AGENTS.md`, `.env.example`

## Out of scope

- The SDK stays at 1.45.3 (see ADR 18).
- Propagating context on outbound calls (only the JWKS fetch exists today).
- Bundling a collector in Compose.
