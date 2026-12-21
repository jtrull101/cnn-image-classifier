# FastAPI UI enhancement

## Goal

A full-featured web interface for the classifier API: model comparison, batch processing, history and
analytics.

## Where the detail is

[`tracker.json`](tracker.json) is the project's original tracker, moved unchanged from the
repository root. It holds the phases, features, validation commands and session log. Some of its
commands predate the current `Makefile`.

## Steps

These statuses are copied from the tracker and were not re-verified.

- [ ] Phase 0 (in progress in the tracker)
- [x] Phase 1
- [x] Phase 2
- [ ] Phases 3 to 7

## Decisions

- `features.json` is now a short index of features; this plan keeps the detailed tracker.

## Feature 7.1 container test entry point

- [x] Add a Docker-required image suite target using the existing integration markers.
- [x] Exercise startup and prediction with no model visible in an isolated container.
- [x] Check real Keycloak model access, the WebSocket handshake and the complete suite.

Preserve the existing loaded-model image tests. Use a read-only empty mount
over the bundled model directory for the empty-registry case. This tests the
runtime condition only. Shipping a separate weight-free artifact remains open.
Unit checks cover Make wiring. Integration, positive and negative cases cover
startup, authentication and the prediction error. Existing concurrent requests
and issuer loss cover load, stress and chaos. No production mutation target changes.

All 194 Makefile tests passed. Separate fault injections detected omitted
Docker preflight, missing tag cleanup and loss of the pytest exit status.
The first empty-registry setup passed tmpfs twice to Testcontainers. With
the read-only directory mount, all 81 image tests passed, including real
Keycloak role checks, WebSocket handshakes, concurrent script calls and
issuer loss. The API returned a 404 problem document for a valid JPEG
without a loaded model and continued to answer health checks.

The first full check hit Docker socket timeouts during Ryuk creation,
followed by a name conflict. It removed its test image.
A fresh run with unchanged concurrency and deadlines passed all 2,200 tests
with 96.87% coverage. The Docker startup contention remains unresolved.
