# TypeScript/Angular SDK

## Goal

The Angular frontend calls the API only through a client generated from the spec, and CI stops a
spec change from silently breaking clients. See ADR 17.

## Steps

- [x] Tests first: wiring (pinned images, exact manifest, targets, CI), no `/api` aliases, operation ids
- [x] Remove the `/api` aliases and `versioning.py`; tests and docs use `/api/v1`
- [x] Operation ids are handler names
- [x] `scripts/generate_sdk.sh`, `make sdk`, `make sdk-check`; client committed under `sdk/typescript`
- [x] `make sdk-build` compiles it with `ngc` (pinned `package.json`, lock file)
- [x] `scripts/api_breaking.sh`, `make api-breaking` (oasdiff, no ignore list); proved it fails on a removed path
- [x] `API Contract` job in `pr-checks.yml`
- [x] docs/SDK.md, ADR 17
- [ ] `make check`, CI; Health Scan AI told (done, 2026-12-14)

## Open questions

- Make `API Contract` a required status check (repository setting, owner's call).
- Publishing the client (registry, signing, `ng-packagr` replacement) when the frontend needs it.
- The Alpine pages still use `fetch`; they move with the Angular frontend.
