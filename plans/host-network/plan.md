# Linux host networking

Share the host namespace so services can use loopback without Docker DNS or port forwarding.

- [x] Identify competing ports and consumers.
- [x] Bind internal services to loopback and update callers.
- [x] Render Compose overlays and run isolated Docker tests.
- [ ] Verify combined host listeners and resolve the full-suite Docker startup timeout.

Test host mode and reject published ports in configuration tests. Check live connectivity,
isolation and recovery with Docker. Exercise bad bindings by mutation. No new throughput
or capacity targets. Open question — which host will run the combined smoke test?
