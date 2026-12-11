# 10. Keycloak tokens replace the API key

Date: 2026-12-10

## Status

Accepted. Supersedes the API key and role decisions of
[ADR 7](0007-sign-in-with-keycloak-through-oauth2-proxy.md).

## Context

Browsers signed in through Keycloak, but the API itself only knew one static key, which nginx added
for signed-in users and scripts held directly. The API could not tell callers apart, roles were
enforced only at the edge, and the key never expired. Health Scan AI, which calls this API, is
moving to Keycloak-issued tokens and owns the realm both apps use.

## Decision

- The API accepts only RS256 bearer tokens of the configured issuer and audience
  (`cnn-image-classifier`), and decides by their `roles` claim: `classifier-user` reads and
  predicts, `classifier-creator` also changes models, datasets and training jobs.
- The static API key is removed. Scripts and services use client credentials.
- nginx only authenticates: it forwards the signed-in user's access token.
- Authentication is on unless `IMG_CLASSIFIER_AUTH_DISABLED=true`.
- The Health Scan AI realm is the shared realm. This repository ships a separate throwaway realm
  only to run and test the classifier alone.

## Consequences

- Breaking: every client that sent `X-API-Key` must send a token instead.
- A token stays valid until it expires (five minutes), even after the user is disabled.
- Long event streams are checked when they open, not while they run.
- While Keycloak is down, cached signing keys keep valid tokens working; new sign-ins fail.
- Without nginx the web pages cannot send a token, so a bare API only works with
  authentication disabled.
