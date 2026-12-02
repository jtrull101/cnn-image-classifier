# 5. Commit the OpenAPI spec

## Context

health-scan-ai calls this API. Its April integration used hand-written HTTP clients and hand-copied
DTOs, which had already fallen behind: they send no `X-API-Key`, which every `/api` route now needs.
FastAPI serves the spec at runtime, but nothing recorded it, so a client couldn't generate an SDK
from a known version or notice when the API changed.

## Decision

The spec is committed as `apps/api/openapi.json`, written by `make openapi` from the app itself and
never edited by hand. A unit test fails when the committed file differs from what the app would
write, so the suite catches a route or schema change made without regenerating it. Clients generate
their SDKs from this file.

## Consequences

- A change to a route or schema needs `make openapi` in the same commit.
- Clients pick up API changes by copying the new spec and regenerating.
- `/ws` is a WebSocket, not an OpenAPI operation, so the spec doesn't describe it.
- `GET /api/analytics/summary`, `GET /api/history` and `GET /api/history/export` declare no response
  model, so their responses are untyped in the spec until they get one.
