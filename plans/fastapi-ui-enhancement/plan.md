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
- [x] Complete the full suite after Docker container creation recovers.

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
The subsequent full run passed with the viewer churn fix. Stress and load are inapplicable to this
message-only change. The injected inference fault verified the error path.

## Queue progress under viewer churn

- [x] Disconnect a viewer during the start, item and terminal frames.
- [x] Verify delivery to remaining viewers and preserve one outcome per upload.
- [x] Test both shared and room broadcasts while membership changes.

Exercise normal delivery, disconnects and subsequent delivery with the real
manager. Cover concurrent viewers and verify the authenticated observer.

All seven new regressions failed before the fix. A disconnect during
start or completion returned 500. A disconnect after a successful image
counted it twice. Snapshotting each audience and checking membership at
send time prevents both problems, including when the last viewer leaves
a room and the room is removed.

| Coverage | Result |
|---|---|
| Unit, positive and negative | 55 focused tests passed. New arrivals joined on the next frame. |
| Integration | The authenticated single-image case and multi-viewer case passed through nginx and Keycloak. |
| Stress and fault injection | All 64 viewers left during the first send. No later sends reached them. Removing one viewer at each batch phase preserved delivery to the other. |
| Load | 20 viewers received 400 frames in order without names. The p95 frame gap was under two seconds. |
| Mutation | Both recipient mutants and all 17 notification mutants were killed. The full gate passed with 21 API and 14 model timeouts outside these modules. |

The final `make check` passed 2,210 tests at 96.92% coverage on the local
Docker host. No isolated runner is needed for this revision.

## Feature 5.2 batch queue

- [x] Test a typed queue independently of the DOM with every phase and event.
- [x] Correlate mixed results using names assigned by position on each submission.
- [x] Connect the generated Angular SDK, disable history and render the queue.
- [x] Verify the page with Chromium, keyboard navigation, axe and the live API.

The server returns separate lists of successes and failures. Use an opaque
upload name for each position so duplicate local names stay distinguishable.
Keep originals in memory. Do not associate a browser queue with global
progress messages, which have no request correlation until after dispatch.
Test capacity and rejection at 100 and 101 files, double submission, failure,
timeout, stale responses, recovery and malformed replies. Run Stryker with
the same tests and no mutation exclusions. Measure browser load once wired.

The first 34 Node tests covered every reducer line, branch and function.
All 99 Stryker mutants were killed. The command runner executes the full
Node test file for every mutation. Node enforces the coverage thresholds
in `make ui-check`. TypeScript checks responses against the generated SDK.
Prettier, ESLint and the TypeScript parser are pinned in the UI lockfile.
The initial Stryker install reported four npm findings. Patched minimatch
and qs overrides cleared them. Rebuilding the existing UI assets produced
identical files.

| Category | Evidence |
|---|---|
| Unit and positive | Duplicate names, upload contents, order, removal and mixed results passed. |
| Negative | Redundant submits, inconsistent counts, missing results and stale responses passed. |
| Stress | 100 files accepted. 101 rejected without changing the selection. |
| Chaos | Timeout and network events followed by retry passed in the reducer. Live failures remain open. |
| Integration and load | Browser and live SDK coverage awaits page wiring. |
| Mutation | 99 killed, none survived, skipped or timed out. Existing Python gates passed with cached results. |

The full check reached the Docker suite after the UI checks passed. Socket
timeouts creating Ryuk containers stopped that run. All 80 focused Python
workflow, privacy and WebSocket tests passed separately. Keep full
verification open until the suite passes on the new revision.

### Browser delivery

- [x] Regenerate the OpenAPI document and Angular SDK for the batch page.
- [x] Match responses to repeated local names and keep shared notifications out of the queue.
- [x] Reproduce and fix lost focus after delayed results and stale bindings on reset.
- [ ] Resolve the equivalent submit guard mutant with approval and rerun the full mutation gate.

The generated client runs on the same origin via Angular HttpClient. Set the
browser deadline to 120 seconds for the whole request. Only an explicit user
action can retry. A delayed-response regression test holds the request until
the pending controls render. Resetting and adding files again must raise no
browser errors. A separate test verifies listeners still receive all shared
frames without unrelated completion toasts.

The CPU smoke run submitted five batches of 21 synthetic inputs to the
repository model through Chromium. Every request returned 200 with 20
predictions and the corrupt file correctly identified at position ten.
Each batch reused the same local filename. Elapsed times including rendering
were 1.42, 1.38, 1.39, 1.25 and 1.34 seconds. All five summaries received
focus and no JavaScript errors were recorded. This local test used an
isolated database with authentication disabled on loopback.

| Coverage | Browser delivery result |
|---|---|
| Unit | All 41 Node cases passed with full line, branch and function coverage for the queue. |
| Integration and positive | The real SDK, CPU inference and five repeated submissions passed. All 72 Chromium tests passed. |
| Negative | Refused files, duplicate names, escaped errors and stale rows passed. |
| Stress | The 101st selection left the existing 100 rows intact. |
| Chaos | Interrupting the upload retained the files. An explicit retry reached FastAPI. |
| Load | Five 21-file batches met the page deadline with no browser errors. |
| Mutation | Incomplete. Stryker killed 125 of 126. Removing the second submit guard leaves identical behavior because only a successful submit changes the queue. |

Axe passed for the queue and navigation after correcting the active link's
contrast. Keyboard and overflow checks covered 390, 768, 1024, 1280 and
1440 pixels. The generated SDK compiled and matched regeneration. No
breaking OpenAPI changes were found. The clean UI build reproduced all
assets. The complete check passed 2,217 Python tests at 96.74% coverage.
Keep the page in progress until the mutation check passes.
