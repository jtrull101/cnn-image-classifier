# 24. Deploy to Kubernetes as one pod with a Helm chart

## Status

Accepted.

## Context

The homelab runs its apps on a k3s cluster managed by Argo CD, with each app's chart in the app's own
repository. The classifier is three processes: the API, oauth2-proxy and nginx. The API keeps
SQLite and its models on local volumes and runs one worker.

## Decision

Ship a Helm chart in `deploy/chart` that runs all three containers in one pod. The API and
oauth2-proxy listen on loopback; nginx alone listens on the pod network, over HTTPS. nginx uses the
same server template as Compose, with its upstreams and ports set by the environment.

## Consequences

- Nothing outside the pod can reach the API or oauth2-proxy without going through nginx's sign-in.
- The three scale together, which suits a single-worker API; scaling out would need a shared
  database first.
- The kubelet can't probe loopback ports over HTTP, so the API's probes run its own health check
  inside the container.
- One template serves Compose and Kubernetes, so the sign-in rules can't drift between them.
