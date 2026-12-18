# Keep health probes from disrupting trace verification

Verify each caller's access record even when Docker also probes health.

- [x] Reproduce with a second health request.
- [x] Check both traces exactly once and validate all health records.
- [x] Run the image test and make check.
- [ ] Resolve the separate Compose setup timeouts before declaring the suite green.

A second request makes the interleaving deterministic. No open questions.

Integration and positive coverage exercise real requests. Negative coverage checks
duplicate and missing records. Unit, stress, chaos, load and mutation are inapplicable
because only the integration test changes.

Replaying the two traces from run 50205745473 failed before the change.
Both orders passed afterwards, and missing or repeated traces failed.

The regression passed in the Docker image and against local Uvicorn.
`make check` stopped after 2,064 passes and four setup errors. Keycloak
hit the 720-second fixture deadline and GPU Compose hit the 900-second
subprocess deadline. Both were running `docker compose up --build`.
