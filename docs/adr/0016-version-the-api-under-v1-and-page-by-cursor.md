# 16. Version the API under /api/v1 and page lists by cursor

Date: 2026-12-14

## Status

Accepted.

## Context

Every route lived under an unversioned `/api`, so any breaking change (ADR 14 made three) reached
every client at once. Lists paged by `skip` and `limit`, which repeats or skips items when the list
changes between requests.

## Decision

- The API is served under `/api/v1`, and only that prefix is in the OpenAPI spec. `/health`, the web
  pages and `/ws` stay where they are.
- The old `/api/...` paths stay as aliases of the same handlers, left out of the spec. Their
  responses carry `Deprecation: true` and a `Link: <successor>; rel="successor-version"` header
  (RFC 9745, RFC 8288), including errors and event streams. The bundled web UI uses `/api/v1`.
- No removal date is set yet. The alias goes in a later change that names one, announced here first.
  Removing it is deleting one `include_router` call in `versioning.mount`.
- `GET /api/v1/history` and `GET /api/v1/training/jobs` accept `cursor` and return `next_cursor`
  (null on the last page). A cursor is opaque and URL-safe. History pages by (timestamp, id) and
  jobs by (created time, id), newest first, so ties keep a stable order and a new or removed item does
  not move the next page. A malformed cursor, or a cursor with `skip`, is a 400 problem document.
- `skip` still works without a cursor, and `total` still counts every match.

## Consequences

- Clients can move to `/api/v1` at their own pace and see the deprecation in every response.
- Both prefixes need the same token and roles, since they share the routers and dependencies.
- A client that follows `next_cursor` no longer sees repeats or gaps while the list changes. One that
  keeps computing offsets is unaffected.
- A breaking change now goes into `/api/v2`, with `v1` kept for a stated window.
- The idempotency keys the global API rules ask for on unsafe operations are not part of this change.
