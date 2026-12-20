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

## Batch upload privacy before feature 5.2

- [x] Reproduce filenames in shared progress and refusal and failure logs.
- [x] Keep filenames in the uploader response and use counts in shared messages.
- [x] Verify the authenticated WebSocket path and mutate the notification functions.
- [ ] Complete the full suite after Docker container creation recovers.

Unit and integration cases cover successful and refused uploads. Inject an
inference exception to cover failure logging. Throughput, capacity and external
service handling are unchanged by the message substitution.

Three unit cases reproduced the leak on `2441eec8`. Reintroducing each
filename independently failed exactly its matching case. The signed-in
observer received start, progress and completion counts. The uploader
received the filename. Warnings identify one-based positions and retain
the existing exception details. This does not sanitize arbitrary third-party
exception text or restrict the audience for aggregate counts.

The pinned mutmut version skips decorated endpoints. The notification
functions now run under the existing gate. All 17 notification mutants
were killed. Across the API, 1,586 were killed and 21 timed out. Across
models, 281 were killed and 14 timed out. No mutants survived. The gate
counts timeouts as detected. No timeouts occurred in the new module.

The initial fix passed 2,194 tests. After extracting the mutation-tested
functions, all 115 focused unit tests passed. The live observer test passed
again through nginx and Keycloak. Two full runs stopped when Docker timed
out creating Ryuk containers for unrelated image, OpenBao and SSO tests.
Keep full verification open. Stress and load are inapplicable to this
message-only change. The injected inference fault verified the error path.
