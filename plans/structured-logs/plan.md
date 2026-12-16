# Structured logs with a trace id

## Goal

One JSON object per log line, each with the trace id of the request behind it. See ADR 15.

## Steps

- [x] Tests first: formatter, middleware, traceparent handling, background tasks, concurrency
- [x] `logging_setup.py`: `JsonFormatter`, `configure_logging`, `TraceMiddleware`
- [x] Wire into the app; uvicorn access log off (Dockerfile, `run_api.py`)
- [x] Image test: container logs are JSON and carry the caller's trace id
- [x] Add the module to the mutation scope
- [x] `make check`, `make mutation`, CI (#173)

## Open questions

- OpenTelemetry traces and metrics (and propagation to outbound calls) are not in this PR. Next
  step: add the SDK with pinned versions and export through OTLP.

## Decisions

- No logging library: the standard library covers it and keeps the dependency list short.
- Only the path is logged: query strings can hold tokens.
