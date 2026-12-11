# Keycloak tokens replace the API key

Goal: the API accepts only Keycloak-issued JWTs, from the same realm as Health Scan AI, and the
classifier can run alone against its own throwaway Keycloak.

- [ ] Failing tests for token validation: signature, expiry, issuer, audience, role, key endpoint down.
- [ ] API validates bearer tokens on HTTP and WebSocket; roles enforced per route.
- [ ] nginx forwards the signed-in user's token; scripts send their own.
- [ ] Local Keycloak (compose override, dev realm, generated certificates).
- [ ] Tests against real Keycloak, nginx and oauth2-proxy.
- [ ] Docs, ADR 0010, `.env.example`, OpenAPI spec, mutation scope.
- [ ] Merge only when the user says so: Health Scan AI still calls the API with `X-API-Key`.
- [ ] Add the classifier clients to the Health Scan AI realm once it is on their `main`.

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
