# Kubernetes

`deploy/chart` is a Helm chart for the classifier. The homelab's Argo CD installs it on the NUC's
k3s from this repository; the homelab repository holds the Argo CD Application, the sealed secrets
and the Keycloak realm.

## What it runs

One pod holds the three containers `docker-compose.yml` runs as separate services. Only nginx
listens off loopback; it reaches the API and oauth2-proxy at `127.0.0.1`.

```mermaid
flowchart LR
    browser[Browser] -->|HTTPS| caddy[Caddy on the NAS]
    caddy -->|HTTPS, cluster CA| traefik[Traefik]
    traefik -->|HTTPS, ServersTransport| nginx
    subgraph pod[classifier pod]
        nginx -->|127.0.0.1:4180| proxy[oauth2-proxy]
        nginx -->|127.0.0.1:8000| api[API]
    end
    proxy -->|tokens, keys| keycloak[Keycloak in platform]
    api -->|signing keys| keycloak
    browser -.->|sign-in| keycloak
```

| Object | Purpose |
|---|---|
| Deployment | One replica, `Recreate`: SQLite and `ReadWriteOnce` volumes allow one API process. Annotated for [Reloader](https://github.com/stakater/Reloader), which restarts it when `<release>-tls` renews or the OIDC Secret is rotated: nginx and oauth2-proxy read both only at start |
| Service | Port 8443 to nginx, HTTPS only |
| Ingress, ServersTransport | Traefik serves the hostname and checks nginx's certificate against the cluster CA |
| Certificate | cert-manager issues `<release>-tls` (with `ca.crt`) from the `nuc-cluster-ca` issuer |
| NetworkPolicy | Only the ingress controller's namespace reaches port 8443 |
| PersistentVolumeClaims | `-data` (predictions, uploads) and `-share` (models, datasets); kept on uninstall and prune |
| ConfigMap | nginx's main config and the server template Compose also uses |

Every container runs as a non-root user with a read-only root filesystem, no capabilities and a
memory limit, and meets the restricted Pod Security Standard.

## Values

`values.schema.json` checks every value; Helm refuses a render that breaks it. Images are pinned by
tag and digest. Change them through Renovate or a reviewed commit.

| Value | Meaning |
|---|---|
| `hostname` | The public name: Ingress host, certificate name, oauth2-proxy's redirect |
| `oidc.issuerUrl` | The realm as Keycloak advertises it; browsers sign in here |
| `oidc.internalUrl` | The same realm at Keycloak's in-cluster address, for tokens and keys |
| `oidc.secretName` | Secret with `client-secret` and `cookie-secret` for oauth2-proxy |
| `roleManager.clientId` | The admin page's service client (see `SSO.md`); empty turns the page off |
| `roleManager.secretName` | Secret with its client secret under `roleManager.secretKey` |
| `tls.certManager` | Off, the chart expects a `<release>-tls` Secret with `tls.crt`, `tls.key` and `ca.crt` |
| `ingress.controllerNamespace` | The only namespace the NetworkPolicy admits (k3s's Traefik: `kube-system`) |

## Testing

```fish
make chart-lint   # helm lint --strict
make test-chart   # render tests, then install into a throwaway k3s (needs Docker)
```

`make helm` downloads the pinned Helm into `.tools/`, checking its SHA-256. CI runs both targets in
the Helm Chart job.
