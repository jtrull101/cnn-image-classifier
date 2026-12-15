# 17. Generate an Angular client, gate breaking changes, remove the /api aliases

Date: 2026-12-14

## Status

Accepted. Supersedes the alias decision of [ADR 16](0016-version-the-api-under-v1-and-page-by-cursor.md);
the rest of ADR 16 stands.

## Context

The frontend will be Angular. It must call the API only through a client generated from the spec, so
a route or schema change shows up as a compile error and not as a runtime surprise. ADR 16 kept the
old `/api` paths as deprecated aliases until a removal date was agreed. The owner has since approved
the breaking changes outright, and Health Scan AI was told they are coming, so the aliases only
cost tests and code.

## Decision

- `sdk/typescript` holds an Angular client (`typescript-angular` generator: injectable services on
  `HttpClient`, typed models). `make sdk` regenerates `sdk/typescript/src` from
  `apps/api/openapi.json`; the generator runs in a container pinned by tag and digest. The code is
  marked `linguist-generated`, and is never edited by hand.
- Operation ids are the handler names (`getHistory`, `listModels`), so generated method names read
  well. They are unique, and a test enforces it.
- The package manifest is written by hand with exact versions and a lock file. The client is private
  and is compiled with `ngc`, not packaged: `ng-packagr` is deprecated and Angular's replacement
  builder still wraps it. Packaging is a later decision, when something publishes the client.
- CI (`API Contract` job) fails when the committed client differs from what the spec generates
  (`make sdk-check`), when it does not compile (`make sdk-build`), or when the spec breaks clients of
  `origin/main`'s spec (`make api-breaking`, `oasdiff breaking --fail-on ERR`). There is no ignore
  list. A breaking change goes into a new prefix, `/api/v2`, with `v1` kept for a stated window.
- The unversioned `/api/...` aliases and their `Deprecation` headers are removed now. Only `/api/v1`
  answers, and an old path gets the 404 problem document.

## Consequences

- Clients of `/api` must move to `/api/v1`. Health Scan AI has been told.
- The Alpine and Jinja pages still call the API with `fetch`. They move onto the generated client
  when the Angular frontend replaces them, not before.
- The generated code uses `// @ts-ignore` in places. It is generated, excluded from review, and never
  edited, so no rule of ours is relaxed to pass it.
- The `API Contract` check is not yet a required status check; making it one is a repository setting
  for the owner to change.
