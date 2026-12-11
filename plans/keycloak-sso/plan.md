# Keycloak sign-in and role-gated model creation

Goal: the UI works with API-key auth on, people sign in through Keycloak, and only holders of the
creator role can create or delete models, datasets and training jobs.

- [x] Failing integration tests: real nginx with the repo template, stand-in oauth2-proxy and API.
- [x] `nginx/templates/default.conf.template`: sign-in, role checks, key injection, machine-client bypass.
- [x] Compose: pinned oauth2-proxy, required key and OIDC settings, API not published.
- [x] Unit tests on the compose file.
- [x] Mutation check on the nginx config: five mutants, one survived, test added.
- [x] Docs (`docs/SSO.md`) and ADR 0007.
- [x] End-to-end run against a real Keycloak and real oauth2-proxy (`tests/integration/test_keycloak_stack.py`).

Decisions:

- Generic `oidc` provider with a top-level `roles` claim, because the `keycloak-oidc` provider adds its own role prefixes.
- Role checks in nginx through `allowed_groups`: nginx `if` runs before the auth subrequest and cannot see roles.
- Non-GET requests continue in an internal `/_creator/` location, since `auth_request` is not allowed in `limit_except`.
