# Keycloak tokens replace the API key

Goal: the API accepts only Keycloak-issued JWTs, from the same realm as Health Scan AI, and the
classifier can run alone against its own throwaway Keycloak.

- [x] Failing tests for token validation: signature, expiry, issuer, audience, role, key endpoint down.
- [x] API validates bearer tokens on HTTP and WebSocket; roles enforced per route.
- [x] nginx forwards the signed-in user's token; scripts send their own.
- [x] Local Keycloak (compose override, dev realm, generated certificates).
- [x] Tests against real Keycloak, nginx and oauth2-proxy.
- [x] Docs, ADR 0010, `.env.example`, OpenAPI spec, mutation scope.
- [x] Merge as a hard cutover, with no window that also accepts the key (user, 2026-12-10).
- [x] Add the classifier clients to the Health Scan AI realm (their #69, merged 2026-12-13).

Decisions (user, 2026-12-10):

- Health Scan AI owns the shared realm (`health-scan-ai`).
- The static API key is removed.
- This repository runs its own Keycloak only to test the classifier in isolation.

Decisions (design):

- The API authorizes; nginx only authenticates. One place decides roles.
- Authentication is on unless `IMG_CLASSIFIER_AUTH_DISABLED=true` is set (development and tests).
- Clients: `cnn-image-classifier` (audience, holds roles), `cnn-image-classifier-ui` (browser
  login), `cnn-image-classifier-service` (scripts). Separate, so an ID token has the wrong audience.
- Roles: `classifier-user`, `classifier-creator`, in a top-level `roles` claim.
