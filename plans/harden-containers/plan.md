# Harden the compose containers

Goal: read-only root filesystem, dropped capabilities, no privilege gain and resource limits.

- [x] Failing tests on `docker-compose.yml`, then the settings.
- [x] API data on named volumes; matplotlib cache in `/tmp`; nginx writable paths in memory.
- [x] Real test: the API writes to its volumes and `/tmp` only (`test_keycloak_stack.py`).
- [ ] Not covered: the throwaway Keycloak in `docker-compose.keycloak.yml`; trusted proxy range
  for oauth2-proxy (it warns that all IPs are trusted for `X-Forwarded-*`).
