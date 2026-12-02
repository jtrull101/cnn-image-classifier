# Commit the OpenAPI spec

Goal: clients generate SDKs from a committed spec that can't drift from the app ([ADR 5](../../docs/adr/0005-commit-the-openapi-spec.md)).

- [x] `img_classifier_api.openapi_spec` renders the spec as stable JSON and writes or checks it.
- [x] `make openapi` writes `apps/api/openapi.json`.
- [x] `test_openapi_spec.py` fails when the committed spec is out of date.
- [ ] Typed response models for `/api/analytics/summary`, `/api/history` and `/api/history/export` (follow-up).

Decisions: the drift check is a unit test rather than a separate CI step, so `make check` and every
workflow that runs the suite enforce it (2026-12-02).
