# Idempotency keys

## Goal

A client that retries a request that starts work (a training job or a dataset download) after a
timeout or dropped connection does not start it twice.

## Approach

- Opt-in `Idempotency-Key` request header (IETF draft semantics) on `POST /training/start`,
  `/datasets/download/url` and `/datasets/download/kaggle`. The other unsafe operations are either
  idempotent (`/models/load`, the DELETEs) or cheap computations.
- `idempotency.py`: an in-process store keyed by (method, path, key), like the job stores; the API
  runs one worker. A key and the request's fingerprint (method, path, body hash) are remembered for
  24 hours, capped at 10 000 entries (oldest evicted).
  - Same key, same request, finished with 2xx: the stored response is replayed with `Idempotent-Replayed: true`.
  - Same key, a different request: 422 problem (`idempotency_key_reused`).
  - Same key while the first request is still running: 409 problem (`idempotency_request_in_progress`).
  - A response that is not 2xx is not stored, so the client can retry.
  - A malformed key (not 1 to 255 printable ASCII characters): 400.
- The check is a route dependency, so it runs after the router's authentication: an unauthenticated
  caller never sees a stored response. A small ASGI middleware records the response of a reserved request.
- Keys are not scoped per user: the API has no per-user ownership, and every creator can already
  read every job.

## Steps

- [x] Tests first: store (unit, fake clock), HTTP behaviour (unit), real app and spec, concurrency (stress), mutation
- [x] `idempotency.py`, wired in `app.py` and the three routes
- [x] Regenerate `openapi.json` and the SDK (`make sdk`); `make api-breaking` must stay clean
- [x] ADR 19, `AGENTS.md`, `docs/SDK.md` note

## Out of scope

- Sharing keys across workers or restarts (needs a database table; the job stores have the same limit).
