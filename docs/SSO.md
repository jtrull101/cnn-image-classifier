# Keycloak sign-in

Every `/api` request and the `/ws` WebSocket need an access token issued by Keycloak
([ADR 10](adr/0010-keycloak-tokens-replace-the-api-key.md)). Browsers sign in through oauth2-proxy;
scripts and services use client credentials.

```mermaid
flowchart LR
    Browser -->|HTTPS| nginx
    Script -->|Bearer token| nginx
    nginx -->|auth subrequest| oauth2-proxy
    oauth2-proxy -->|OIDC| Keycloak
    nginx -->|Bearer token| API
    API -->|signing keys| Keycloak
```

A request with its own bearer token skips the login on `/api` and `/ws` only; web pages always need
a session. nginx only authenticates. The API checks the token's signature, issuer, audience and expiry, and
decides by role.

## Roles

| Role (default name) | Allows |
|---|---|
| `classifier-user` | Opening the app, predictions, history, analytics, reading models, datasets and jobs, the progress WebSocket |
| `classifier-creator` | Everything above, plus any non-GET request under `/api/v1/training`, `/api/v1/datasets` and `/api/v1/models` |
| `classifier-admin` | The admin page (`/admin-ui`, `/api/v1/admin`): listing users, granting and revoking the creator and admin roles |

`/health` needs no token. Change the names with `IMG_CLASSIFIER_USER_ROLE`,
`IMG_CLASSIFIER_CREATOR_ROLE` and `IMG_CLASSIFIER_ADMIN_ROLE`.

## The admin page

On the homelab, anyone on the LAN can register, and the realm gives every user `classifier-user`.
Admins grant `classifier-creator` and `classifier-admin` on `/admin-ui`. The realm's deploy creates
the first admin (ADR 0026 in the homelab repo).

The API grants roles through Keycloak's admin API, as a service client that Keycloak lets only list
users, see this API's client and map those two roles. It can't edit, delete or reset anyone, or hand
out another app's roles. An admin can't remove their own admin role, so whoever is acting stays an
admin. `classifier-user` comes from the realm's default role, so the page can't revoke it: disable
the account in Keycloak to lock someone out.

| Variable | Value |
|---|---|
| `IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID` | The service client; unset turns the page off (it answers 503) |
| `IMG_CLASSIFIER_ROLE_MANAGER_SECRET` | Its secret |
| `IMG_CLASSIFIER_ROLE_MANAGER_REALM_URL` | Only if the API reaches Keycloak at another address than the issuer |

## Run it alone, with its own Keycloak

`make up-local` creates certificates and random secrets (`keycloak/local.env`) and starts the app
with a throwaway Keycloak. Open `https://localhost` and sign in as `viewer` or `creator` with
`IMG_CLASSIFIER_LOCAL_PASSWORD` from that file. Trust `nginx/certs/cert.pem` and
`keycloak/certs/ca.crt`. `make down-local` removes it and its data.

A script gets a token like this:

```bash
curl --cacert keycloak/certs/ca.crt \
  -u "cnn-image-classifier-service:$SERVICE_CLIENT_SECRET" -d grant_type=client_credentials \
  https://localhost:8443/realms/cnn-image-classifier-local/protocol/openid-connect/token
```

and sends `Authorization: Bearer <access_token>`. Tokens last five minutes.

## Use a shared Keycloak

The shared realm is Health Scan AI's; add the classifier's clients to its realm file. The local
realm, `keycloak/cnn-image-classifier-local-realm.json`, shows what is needed:

| Client | Purpose |
|---|---|
| `cnn-image-classifier` | Bearer only. Holds the roles and is the audience of access tokens |
| `cnn-image-classifier-ui` | Confidential, standard flow, PKCE S256. Redirect URI `<public URL>/oauth2/callback` |
| `cnn-image-classifier-service` | Service account for scripts and services |

Give each `fullScopeAllowed: false`, scope mappings for the classifier's roles only, a client-role
mapper to a multivalued `roles` claim, and an audience mapper for `cnn-image-classifier`. Without
the first two, another app's audience can end up in a token.

## Configure the app

Copy `.env.example` to `.env`, set the values below, then `make up`.

| Variable | Value |
|---|---|
| `IMG_CLASSIFIER_OIDC_ISSUER_URL` | The realm URL as Keycloak advertises it, `https://…/realms/<realm>` |
| `IMG_CLASSIFIER_OIDC_JWKS_URL` | Only if the API reaches Keycloak at another address than the issuer |
| `IMG_CLASSIFIER_OIDC_CA_CERT` | Path inside the API container of a private CA, mounted by you |
| `IMG_CLASSIFIER_OIDC_AUDIENCE` | Default `cnn-image-classifier` |
| `IMG_CLASSIFIER_OIDC_CLIENT_ID`, `..._CLIENT_SECRET` | The `-ui` client |
| `IMG_CLASSIFIER_OIDC_COOKIE_SECRET` | 32 random bytes, base64url |
| `IMG_CLASSIFIER_PUBLIC_URL` | Where users open the app, no trailing slash |

oauth2-proxy and the API must reach Keycloak from their containers, and the browser must reach it
too. When those addresses differ, follow `docker-compose.keycloak.yml`: it skips discovery and sets
the login, token and key URLs separately. A private CA also goes to oauth2-proxy through
`OAUTH2_PROXY_PROVIDER_CA_FILES`.

The API caches Keycloak's signing keys and refreshes them in the background every four minutes, so
requests never wait on Keycloak while keys are cached. A request waits for a fetch only when there
are no keys yet, when a token names a key the cache lacks (at most one such fetch every 30 seconds),
or after an hour of failed refreshes; with Keycloak unreachable then, the API answers 503.

## Running without Keycloak

`IMG_CLASSIFIER_AUTH_DISABLED=true` turns authentication off, for development and tests only.
Without it the API refuses to start unless an issuer is configured. The web pages get their token
from nginx, so a bare API (`apps/api/run_api.py`) needs this switch to serve them.
