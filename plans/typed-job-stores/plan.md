# Typed job stores

## Goal

Training and download jobs lived in `dict[str, dict[str, Any]]`, so a misspelt key or a wrong type
only failed at run time. Keep them in a typed store instead.

## Approach

- `JobStore[T]` (`apps/api/img_classifier_api/job_store.py`) holds frozen pydantic records by id.
  `update` returns a validated copy and rejects unknown fields and wrong types.
- The record is the public response model (`TrainingStatusResponse`, `DownloadStatusResponse`), now
  frozen, so the hand-written `_status_response` mappers are gone and the OpenAPI spec is unchanged.
- `update` of a removed job returns None. A task that outlives a cancelled job no longer raises
  `KeyError`.
- The unused `request` copy kept in each training job is dropped; nothing read it.

## Steps

- [x] Store with tests first
- [x] Training router on the store
- [x] Download router on the store
- [x] Existing tests build typed records
- [x] `make check` and CI (#172)

## Decisions

- Records are the response models, not separate dataclasses: one type to keep in step, and a stored
  job is already what the API returns.
