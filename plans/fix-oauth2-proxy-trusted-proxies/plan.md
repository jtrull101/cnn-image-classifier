# Limit which proxies oauth2-proxy trusts

oauth2-proxy warned that, with `--reverse-proxy`, every connecting IP may set `X-Forwarded-*`.

- [x] Failing test on the compose file, then `OAUTH2_PROXY_TRUSTED_PROXY_IPS` set to the private
  ranges (the service is only reachable inside the compose network).
- [x] Real check: the warning is gone and sign-in through nginx still works (`test_keycloak_stack.py`).
