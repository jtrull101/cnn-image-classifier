# Keycloak sign-in

With Docker Compose, people sign in through Keycloak and nginx decides what they may do by role.
Scripts keep using the API key.

```mermaid
flowchart LR
    Browser -->|HTTPS| nginx
    Script -->|X-API-Key| nginx
    nginx -->|auth subrequest| oauth2-proxy
    oauth2-proxy -->|OIDC| Keycloak
    nginx -->|adds X-API-Key| API
```

## Roles

| Role (default name) | Allows |
|---|---|
| `classifier-user` | Opening the app, predictions, history, analytics, reading models, datasets and jobs, the progress WebSocket |
| `classifier-creator` | Everything above, plus any non-GET request under `/api/training`, `/api/datasets` and `/api/models` (start training, download or delete datasets, load, activate or unload models) |

`/health` needs no sign-in. Change the names with `IMG_CLASSIFIER_USER_ROLE` and
`IMG_CLASSIFIER_CREATOR_ROLE`.

## Set up Keycloak

Any realm works.

1. Create a client: OpenID Connect, client authentication on (confidential), standard flow on.
   Valid redirect URI: `<public URL>/oauth2/callback`.
2. Create the two client roles above.
3. Add a mapper to the client's dedicated scope: type *User Client Role*, client the one you
   created, token claim name `roles`, multivalued, add to ID token and access token.
4. Give people the roles, directly or through groups.

## Configure the app

Copy `.env.example` to `.env` and set the `IMG_CLASSIFIER_OIDC_*`, `IMG_CLASSIFIER_PUBLIC_URL` and
`IMG_CLASSIFIER_API_KEY` values, then `make up`. Compose refuses to start when one is missing.

| Variable | Value |
|---|---|
| `IMG_CLASSIFIER_OIDC_ISSUER_URL` | The realm URL as Keycloak advertises it, for example `https://keycloak.example.com/realms/main` |
| `IMG_CLASSIFIER_OIDC_CLIENT_ID`, `..._CLIENT_SECRET` | From step 1 |
| `IMG_CLASSIFIER_OIDC_COOKIE_SECRET` | 32 random bytes, base64url |
| `IMG_CLASSIFIER_PUBLIC_URL` | Where users open the app, no trailing slash |
| `IMG_CLASSIFIER_API_KEY` | Held by nginx for signed-in users; scripts send it themselves |

## Public or private network

oauth2-proxy must reach the issuer URL from inside its container, and the browser must reach it
too, because Keycloak serves the login page.

- **Public Keycloak:** use its public URL.
- **Private network:** use a name both can resolve. Give the container the name with
  `extra_hosts` or a shared compose network in a `docker-compose.override.yml`, and set Keycloak's
  hostname so its issuer matches that URL.
- **Different internal and public addresses:** set `OAUTH2_PROXY_SKIP_OIDC_DISCOVERY=true` with
  `OAUTH2_PROXY_LOGIN_URL` (public) and `OAUTH2_PROXY_REDEEM_URL` and `OAUTH2_PROXY_OIDC_JWKS_URL`
  (internal) in the override file.

## Scripts and services

A request that carries its own `X-API-Key` skips the sign-in and goes straight to the API, which
checks the key. This is why compose requires `IMG_CLASSIFIER_API_KEY`: without it the API would
accept those requests unauthenticated. nginx drops any `X-Auth-Request-User` such a client sends.

## What nginx checks

The role checks live in `nginx/templates/default.conf.template`, and
`tests/integration/test_nginx_sso.py` runs that file in a real nginx. The API itself only checks the
key, so nginx must stay the only way in: the `api` and `oauth2-proxy` services publish no ports.
