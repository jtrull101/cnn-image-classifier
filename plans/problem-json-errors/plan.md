# Errors as problem+json

## Goal

One error shape for the whole API, RFC 9457 `application/problem+json`, declared in the OpenAPI spec.
Item 7 of `plans/next-work/plan.md`, first of five PRs. See ADR 14.

## Steps

- [x] Tests first: handlers (HTTP errors, headers, 422, 500, `code`), spec declares only `Problem`
- [x] `img_classifier_api/problem.py`: `Problem`, `FieldError`, `ProblemError`, `install`
- [x] Replace `ErrorDetail` and `SecretStoreProblem`; `make openapi`
- [x] Docs: ADR 14, `docs/KAGGLE.md`, `AGENTS.md`
- [x] `make check` green locally (one image health test flaked under load, passes alone)

## Open question

The Kaggle 503 and validation 422 `detail` shapes change (ADR 14). If a client depends on them,
the `/v1` PR can keep the old shapes on the unversioned routes.
