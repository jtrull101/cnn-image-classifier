# Require the API key on the WebSocket endpoint

Goal: `/ws` refuses connections without the API key when one is configured, like the HTTP routes.

- [x] Failing tests: missing, wrong and empty keys are refused; a valid key and disabled authentication connect.
- [x] One shared check for HTTP and WebSocket, with a constant-time comparison.
- [x] Live test against the real container.
- [x] Document it in `AGENTS.md`.

Decisions:

- The key comes from the `X-API-Key` header only. A URL parameter would end up in access logs.
- The web UI sends no key on any request, so it already only works with authentication off. Giving it key support is separate work.
