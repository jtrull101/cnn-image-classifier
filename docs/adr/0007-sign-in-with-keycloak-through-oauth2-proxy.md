# 7. Sign in with Keycloak through oauth2-proxy

## Context

The web UI sends no API key, so it only works with authentication off. The app is deployed next
to health-scan-ai, which already runs Keycloak. Only users with a specific role may create models.

## Decision

Run oauth2-proxy (generic OIDC provider) beside nginx. nginx uses `auth_request` with oauth2-proxy's
per-request `allowed_groups`: the user role for everything, the creator role for non-GET requests
under `/api/training`, `/api/datasets` and `/api/models`. For signed-in users nginx adds the
API key, so the browser never holds it. Requests that bring their own `X-API-Key` bypass the
sign-in and are judged by the API. Compose requires the key so that bypass is never open.

The role names reach nginx through a top-level `roles` token claim, configurable.

## Consequences

- No application code changes; the API still checks `X-API-Key` and `/ws` still checks it.
- Authorization is by URL and method in nginx, so a new endpoint that creates models must be put
  under one of the three prefixes or added to the template.
- nginx must be the only way in. The API itself has no notion of users or roles.
- Per-user audit in the API and per-object permissions would need token validation in the API.
