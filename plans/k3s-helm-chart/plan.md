# Helm chart for the NUC's k3s

Goal: the classifier runs on the homelab NUC's k3s, installed by Argo CD from `deploy/chart`, signed
in through the shared Keycloak, with the same sign-in rules as Compose.

- [x] One nginx server template for Compose and the chart (`deploy/chart/files/nginx`), upstreams
      and ports from the environment; Compose and its tests updated.
- [x] Chart: one pod (API, oauth2-proxy, nginx on loopback), Service, Ingress, ServersTransport,
      Certificate, NetworkPolicy, kept PVCs; `values.schema.json` for every value.
- [x] Pinned Helm in the Makefile (`make helm`, `chart-lint`, `test-chart`).
- [x] Render tests (`tests/unit/test_chart_render.py`) and a k3s install test
      (`tests/integration/test_chart_k3s.py`) in a new CI job.
- [x] Docs (`docs/KUBERNETES.md`) and ADR 0024.
- [x] Restart on a renewed certificate or rotated OIDC Secret: the Deployment names both for
      Reloader, which the homelab runs (its ADR 0025); render test.
- [ ] Homelab repo: the `classifier` realm (client roles, mappers, scope), sealed secrets, the Argo
      CD Application and the Caddy route.
- [ ] Publish a current API image (main's CI has been red since Dec 21) and pin it.

Decisions:

- One pod, not three Deployments: the API and oauth2-proxy stay unreachable except through nginx,
  and the single-worker API can't scale out anyway (ADR 0024).
- The official nginx image as uid 101 with its own main config, not nginx-unprivileged, which lags
  upstream releases.
- oauth2-proxy skips OIDC discovery: browsers use Keycloak's public URL, tokens and keys come from
  the in-cluster one, checked against the cluster CA.
- The k3s test runs in CI, not on the NAS, to keep memory free for the NAS's own services.
