# Keep health probes from disrupting trace verification

Verify each caller's access record even when Docker also probes health.

- [x] Reproduce with a second health request.
- [x] Check both traces exactly once and validate all health records.
- [x] Run the image test and make check.
- [x] Resolve the separate Compose setup timeouts before declaring the suite green.

A second request makes the interleaving deterministic. No open questions.

Integration and positive coverage exercise real requests. Negative coverage checks
duplicate and missing records. Stress, chaos, load and mutation are inapplicable
for the logging assertion. Unit tests cover the Make recipe and fixture lifecycle.

Replaying the two traces from run 50205745473 failed before the change.
Both orders passed afterwards, and missing or repeated traces failed.

The regression passed in the Docker image and against local Uvicorn.
`make check` stopped after 2,064 passes and four setup errors. Keycloak
hit the 720-second fixture deadline and GPU Compose hit the 900-second
subprocess deadline. Both were running `docker compose up --build`.

## Reuse the check image

- [x] Reproduce competing image exports during the three parallel fixture setups.
- [x] Prove the Make recipe must pass its build to all workers.
- [x] Use a unique image tag per check and separate Compose projects. Keep standalone
  pytest builds working. Let the parent release the tag after all workers finish.
- [x] Verify both invocation modes and run the complete suite without changing deadlines.

The Docker trace, GPU Compose and Keycloak stack tests passed with a shared image.
The standalone build-failure test inherited that tag and missed its simulated failure.
It now clears the tag for that case. A separate test checks that the worker only
inspects Docker and leaves cleanup to Make. All 12 fixture tests passed with and
without the variable set.

## WebSocket handshake in the Keycloak suite

Job 155390951803 timed out opening the script WebSocket after TLS connected.
- [x] Exercise simultaneous authenticated upgrades against the isolated TLS stack.
- [x] Verify the client handles TLS reads and writes without racing across threads.
- [x] Keep the existing deadline and check browser, script and forged credentials.

Use the real stack for positive, negative and concurrent handshakes, the existing
Keycloak outage and authenticated load tests for chaos and load, and the original
client for regression comparison. No production module changes.

The old client passed 400 local upgrades. A separate TLS diagnostic failed the
single-thread check on the old client and passed with asyncio. This removes a
possible race without extending the deadline. The exact CI stall was not
reproduced locally. All 2,093 tests passed, including 20 concurrent upgrades.
