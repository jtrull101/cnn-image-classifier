# Refresh signing keys in the background

Goal: no request waits on Keycloak while the API holds its signing keys, which also ends the
6 s stalls that failed `test_grpc_concurrent_reads` in CI.

Cause: pyjwt's `PyJWKClient` refetches an expired key set (every 300 s) on the request path while
holding a lock all requests share. A slow fetch held up every concurrent HTTP and gRPC call.

- [x] Reproduce: a request after the key set ages, with Keycloak stuck, times out
      (`test_a_request_after_the_key_set_ages_does_not_wait_for_keycloak`).
- [x] `_SigningKeys` in `auth.py`: one-hour key set, background refresh after four minutes, retry
      after 30 s on failure, single refresh at a time.
- [x] Unit, negative, concurrency and stuck-Keycloak tests (`apps/api/tests/unit/test_signing_keys.py`).
- [x] Docs (`docs/SSO.md`).
- [x] Mutation run on `auth.py`: 228 killed, 2 timed out, none survived.
- [x] CI's Docker job runs the stack's gRPC load test: 5 runs, no stalls.

Decisions:

- Refresh-ahead on a request, not a timer thread: nothing runs while the API is idle, and the
  first request after the interval starts the refresh.
- Keep serving cached keys for up to an hour while refreshes fail. Tokens still expire on their own
  schedule; past the hour a request waits and gets 503 if Keycloak is still down.
- The warning names only the error's type: its text can carry hostnames.
