# 14. Send errors as problem+json

Date: 2026-12-14

## Status

Accepted.

## Context

Errors came in four shapes: FastAPI's `{"detail": "text"}`, a validation list in `detail`, a
nested object in `detail` for the Kaggle credential failure, and Starlette's plain-text 500. The
OpenAPI spec described only some of them, as `application/json` with an `ErrorDetail` schema. SDKs
generated from it could not type every error, and clients had no stable field for a machine-readable
reason.

## Decision

Every error is an RFC 9457 document served as `application/problem+json`: `type` (`about:blank`),
`title` (the status phrase), `status`, `detail`, `instance` (the request path), plus the extension
members `code` (a machine-readable reason, set by `ProblemError`) and `errors` (one `location`,
`message` and `type` per invalid field).

- `detail` stays a readable string, so clients and the web UI that show `detail` keep working.
- Validation errors never repeat the submitted values. Unexpected failures show only a fixed
  message; the cause stays in the server log.
- `problem.install` registers the handlers and rewrites the OpenAPI spec so every 4xx and 5xx
  response refers to one `Problem` schema. `ErrorDetail`, `HTTPValidationError`, `ValidationError`
  and `SecretStoreProblem` are gone from the spec.

## Consequences

- The media type of error bodies changes from `application/json`. A client that parses JSON
  whatever the media type is unaffected; one that checks for `application/json` must accept
  `application/problem+json`.
- The Kaggle 503 moves its `code` from inside `detail` (an object) to a top-level `code` member, and
  `detail` becomes the message string. A validation 422's `detail` changes from a list to a
  string, with the list in `errors`. Both break a client that read the old shapes.
- The `/v1` versioning work, planned next, is the place to make these changes without surprising
  existing clients.
