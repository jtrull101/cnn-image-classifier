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

## Comparison failure handling

At `2441eec8`, the phase summaries for 3 and 4 say pending while every
individual entry says completed. Keep the original tracker as historical
evidence. The browser suite passed 58 cases but only checked that /compare
loaded. Batch, history and analytics still lack HTML pages.

- [x] Reproduce the winner banner when every model returns ERROR.
- [x] Show a failure message and keep individual errors visible.
- [x] Check mixed results, valid zero confidence and the highest successful score.

Use Chromium with synthetic uploads and controlled API responses for positive
and negative cases. Check the actual endpoint separately. This change concerns
rendering only, with no added load, dependency, retry or concurrency behavior.

| Check | Evidence |
|---|---|
| Unit | The existing prediction router tests passed, including the per-model ERROR response. |
| Integration and negative | A stale model list triggered two failures on the live endpoint. Chromium reproduced the invalid banner before the fix and showed the alert afterwards. |
| Positive | A valid zero beat a failed model and the higher of two successful scores won. All 61 browser cases passed. |
| Accessibility | The alert initially measured 4.45:1 contrast. The corrected alert and both winning banners passed a scoped axe-core 4.10.3 check. |
| Mutation | Three temporary HTML mutations were caught by the browser cases. The changes only affect template markup. |
| Stress, chaos and load | Inapplicable to these visibility conditions. The request count, execution limits and failure behavior of the endpoint are unchanged. |

The assets rebuilt identically. The first full check passed 2,162 tests but three
Docker operations timed out while a separate system prune was running.
After the prune exited, the unchanged rerun passed all 2,190 tests with
96.77% coverage. Both test containers and the original image tag were gone
before the rerun. The rerun removed its own image successfully.
