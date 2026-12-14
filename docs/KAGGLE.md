# Kaggle downloads

`POST /api/v1/datasets/download/kaggle` takes `dataset` (`owner/name`), optional `name` and `extract`.
It no longer takes `kaggle_username` or `kaggle_key`: the API reads them from OpenBao.

## Secret

A KV v2 secret (default mount `secret`, path `img-classifier/kaggle`) with two non-empty fields:

```fish
bao kv put -mount=secret img-classifier/kaggle username=<kaggle user> key=<kaggle api key>
```

Give the API's token or AppRole a policy that can only read it:

```hcl
path "secret/data/img-classifier/kaggle" { capabilities = ["read"] }
```

## Settings

| Variable (`IMG_CLASSIFIER_OPENBAO_` prefix) | Meaning | Default |
|---|---|---|
| `ADDR` | OpenBao URL. `https` required (`http` only for loopback) | none, required |
| `TOKEN` | Token, or | none |
| `ROLE_ID` + `SECRET_ID` | AppRole (not both with a token) | none |
| `APPROLE_MOUNT` | AppRole auth mount | `approle` |
| `KV_MOUNT` | KV v2 mount | `secret` |
| `KAGGLE_SECRET_PATH` | Secret path | `img-classifier/kaggle` |
| `CA_CERT` | CA file for a private CA; verification is never disabled | system roots |
| `TIMEOUT_SECONDS` | Per-request timeout | `5` |

## Errors

The lookup runs when the request arrives. Failure answers `503` as a
[problem document](adr/0014-send-errors-as-problem-json.md) whose `code` member is one of the values
below and whose `detail` says what to fix, and creates no job. Messages never contain a secret.

| `code` | Fix |
|---|---|
| `openbao_not_configured` | Set the variables above |
| `openbao_unreachable` | Check address, TLS, network; OpenBao may be sealed |
| `openbao_auth_failed` | Check token/AppRole and its policy |
| `kaggle_secret_unavailable` | Create the secret with `username` and `key` |
