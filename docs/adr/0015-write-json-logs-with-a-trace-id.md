# 15. Write JSON logs with a trace id

Date: 2026-12-14

## Status

Accepted.

## Context

The API logged plain text through `logging.basicConfig`, and uvicorn logged its own access lines in
another format. A line could not be tied to the request that caused it, and a log pipeline had to
parse several layouts.

## Decision

- Every log line, uvicorn's included, is one JSON object on stderr: `timestamp` (UTC), `level`,
  `logger`, `message`, `trace_id`, plus `exception` and any `extra` fields.
- `TraceMiddleware` sets the trace id for each HTTP request, from a valid W3C `traceparent` header or
  a new random one, and returns it in the `X-Trace-Id` response header. It is held in a context
  variable, so background tasks and `asyncio.to_thread` calls log under it.
- The middleware writes one access line per request (`method`, `path`, `status`, `duration_ms`).
  uvicorn's own access log is off (`--no-access-log`). The query string and headers are never logged,
  because they can carry tokens.
- No new dependency: the formatter and middleware are about 100 lines on the standard library and
  Starlette.

## Consequences

- Log consumers get one format. A client or support request can quote `X-Trace-Id` to find its lines.
- A malformed `traceparent` is ignored, not rejected.
- OpenTelemetry traces and metrics are a separate step. The trace id here is the W3C trace id, so an
  OpenTelemetry SDK can later take over without changing what clients see.
- Lines written by TensorFlow's C++ runtime before Python starts are not JSON.
