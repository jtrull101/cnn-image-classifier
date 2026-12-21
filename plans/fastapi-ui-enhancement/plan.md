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

## Feature 6.4 browser and API guide

- [x] Replace the malformed README startup block and unauthenticated service examples.
- [x] Document the shipped browser pages and distinguish API-only operations.
- [x] Check every published HTTP operation against OpenAPI and build the site.

Keep the original tracker as a historical record. Verify the live branch's
navigation and API shape separately. This documentation change needs a
positive route check and a negative missing-guide check. No runtime behavior,
performance budget, dependency or production mutation target changes.

The route test failed before the guide existed and now matches all 35 HTTP
operations on 2441eec8. Update the guide with any new operation. The strict
site build and all 2,191 tests passed at 96.91% coverage.

The fish example ran against the isolated Compose stack with its assigned
HTTPS port, temporary certificate and a synthetic JPEG. The authenticated
request returned all four documented fields, kept the token out of output
and left the history count unchanged. Stress, load, chaos and production
mutation scenarios are inapplicable to this documentation-only change.
