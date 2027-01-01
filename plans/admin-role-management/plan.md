# Admin page: grant and revoke classifier roles

## Goal

Admins manage who may create in the app itself, not in Keycloak's console. On the homelab anyone on
the LAN registers and gets `classifier-user` by default; admins grant `classifier-creator` and
`classifier-admin` (homelab ADR 0026).

## Approach

- `auth.require_admin`: the admin role, held by a token that names its user; returns the subject.
- `role_manager.py`: Keycloak's admin API as the role-manager service client (client credentials,
  cached token, the in-cluster realm URL, the cluster CA). It lists users with their classifier
  roles and maps only the creator and admin roles. Keycloak's fine-grained permissions stop
  anything else anyway.
- `routers/admin.py`: `GET /api/v1/admin/users` (search, cursor), `PUT`/`DELETE
  /api/v1/admin/users/{id}/roles/{role}`. 404 for the default role or any other role, 409 for
  removing your own admin role, 502 when Keycloak refuses the client, 503 when Keycloak is down or
  no role manager is configured.
- `/admin-ui`: a table of users with a switch per role, calling the API like the other pages.
- Chart: `roles.admin`, `roleManager` (client id, Secret), the in-cluster realm URL; Reloader
  watches the Secret; the default realm is `apps`.

## Steps

- [x] `require_admin` and the admin role setting
- [x] Role manager, unit tests against a fake admin API (token cache, refusals, outages, burst)
- [x] Routes and unit tests (who may call, pages, bad cursors, self-demotion, failures as problems)
- [x] Integration test against a real Keycloak set up as the homelab's realm Job does (grants,
  idempotence, wrong secret, Keycloak refusing another app's role, burst, Keycloak paused)
- [x] Admin page and nav links; `api.put`, and 204 handled by `api.delete`
- [x] Chart values, schema, render tests; the chart's k3s test creates the Secret
- [x] OpenAPI spec and TypeScript SDK regenerated; docs (`SSO.md`, `KUBERNETES.md`)
- [x] Mutation testing of `role_manager.py`, `routers/admin.py` and `auth.py` with no survivors
- [x] A Playwright test of the page

## Decisions

- `classifier-user` stays a default role: the page shows it but can't revoke it (Keycloak grants it
  through a composite). Locking someone out is disabling the account in Keycloak.
- The page uses `window.utils.api` like the other Jinja pages rather than the TypeScript SDK, which
  those pages don't load.
- The users cursor holds a Keycloak offset: a registration between pages can shift a page by one.
