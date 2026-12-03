# 8. Read Kaggle credentials from OpenBao

Status: accepted

## Context

Clients sent `kaggle_username` and `kaggle_key` in each download request, so every user handled
the secret, and it passed through the browser, proxies and request logs.

## Decision

The API reads one KV v2 secret from OpenBao when a download request arrives, over verified TLS,
with a token or AppRole. Settings come from the environment. The request fields are removed
(breaking change). A failed lookup answers a typed `503` before any job is created.

## Consequences

- Clients and the UI no longer hold Kaggle secrets; rotation happens in OpenBao.
- Kaggle downloads need a reachable OpenBao; without one they return 503.
- API clients that send the old fields must drop them (unknown fields are ignored).
- A token or AppRole secret id is now a deployment secret of the API.
