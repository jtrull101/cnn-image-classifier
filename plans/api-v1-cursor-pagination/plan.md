# /api/v1 and cursor pagination

## Goal

Version the API so breaking changes stop reaching every client at once, and page lists so they do
not repeat or skip items. See ADR 16.

## Steps

- [x] Tests first: versioning (alias parity, deprecation headers, spec only lists v1), cursors, paging
- [x] `versioning.py`: mount each router at `/api/v1` and as an undocumented `/api` alias
- [x] `pagination.py`: opaque cursors; history and training jobs take `cursor`, return `next_cursor`
- [x] Move the web UI, e2e tests and docs to `/api/v1`; regenerate the spec
- [x] ADR 16, AGENTS.md; add both modules to the mutation scope
- [x] `make check`, `make mutation`, CI (#174)

## Open questions

- When to remove the `/api` alias: needs a date agreed with the clients that still use it (Health Scan
  AI is one).
- Idempotency keys on unsafe operations (global API rules) are not covered here.
- Other lists (models, datasets) are not paged; they return everything, which is small today.

## Decisions

- Aliases, not redirects: a 307 would drop auth headers across some clients and doubles requests.
- Cursors are not signed. They only name a position, and every cursor is validated, so a forged one
  can at worst pick a different starting point in data the caller may read anyway.
