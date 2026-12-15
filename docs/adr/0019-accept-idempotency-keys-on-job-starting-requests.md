# 19. Accept idempotency keys on job-starting requests

Date: 2026-12-15

## Status

Accepted.

## Context

`POST /training/start` and the dataset download routes start long-running work. A client that times
out or loses its connection cannot tell whether the request ran, and a retry starts a second training
job or download.

## Decision

- The three job-starting routes (`/training/start`, `/datasets/download/url`,
  `/datasets/download/kaggle`) accept an optional `Idempotency-Key` header: 1 to 255 printable ASCII
  characters. Without it nothing changes. The other unsafe operations are idempotent (`/models/load`,
  the DELETEs) or cheap computations, so they do not take it.
- The first request with a key runs. A repeat of the same request (same method, path and body) after
  it finished with 2xx gets the stored response with `Idempotent-Replayed: true`. A different request
  with the same key is 422 `idempotency_key_reused`; a repeat while the first still runs is 409
  `idempotency_request_in_progress`; a malformed key is 400 `idempotency_key_invalid`.
- A response that is not 2xx, or is over 64 KiB, is not stored, so the client can retry.
- Keys are remembered in process memory for 24 hours, at most 10 000 (the oldest are evicted), like
  the job stores. The check is a route dependency, so it runs after authentication: an
  unauthenticated caller never sees a stored response.
- Keys are not scoped per user. The API has no per-user ownership, and every creator can already
  read every job.

## Consequences

- Keys are lost on restart and not shared between workers; the API runs one worker. A shared store
  needs a database table.
- A client library should send a fresh random key (a UUID) per logical operation and reuse it on retries.
- The generated client gains an optional header parameter on the three methods, which is not a
  breaking change.
