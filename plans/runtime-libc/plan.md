# Evaluate a patched classifier runtime

Keep Trivy's HIGH and CRITICAL policy and preserve the CPU and GPU runtime contracts.
The image scan on main at `3c617d03` and PR 194 reported CVE-2026-146838 in
Debian 13 libc6 2.41-12+deb13u6. Debian lists no fixed stable package.

- [x] Check the upstream advisory and identify a candidate with the fix.
- [x] Verify the candidate package database, image provenance and scanner coverage.
- [x] Test the patched runtime and the shared libraries needed by Python and OpenCV.
- [x] Build the full API image and scan it using the same Trivy policy as CI.
- [x] Run make check, including CPU and GPU paths, and review deployment tradeoffs.

## Evidence and decisions

[Debian status](https://security-tracker.debian.org/tracker/CVE-2026-146838)
and [upstream advisory](https://sourceware.org/git/?p=glibc.git;a=blob_plain;f=advisories/GLIBC-SA-2026-0036;hb=HEAD).
Verify the actual patched source as well as the scan, since different distributions
publish different advisory feeds. Keep the builder and the pinned Python environment.

## Coverage

| Category | Scenario |
|---|---|
| Unit | Assert the runtime is immutable and the builder remains independent |
| Integration | Start the real container and run the Compose and Testcontainers suites |
| Positive | Import native libraries, predict, train, verify HTTPS trust and run as non-root |
| Negative | Reject the affected base and fail on serious scan findings or unintended package managers |
| Stress | Existing resource sizing and upload boundary tests |
| Chaos | Existing Keycloak outage and OpenBao recovery tests |
| Load | Existing concurrent authenticated API requests with a latency budget |
| Mutation | Substitute the old runtime and prove the regression check fails. No Python service logic changes |

## Open questions

Will the candidate preserve native imports, GPU detection, certificates and least privilege?

## Candidate verification

- Reject Chainguard glibc-dynamic because the public registry lacks versioned tags.
- UBI Micro 10.3-1797495513 includes glibc 2.39-147.el10_3.3. Its RPM changelog
  names CVE-2026-146838 and RHEL-329128. Trivy identified Red Hat 10.3 and scanned
  23 packages with zero HIGH or CRITICAL findings on the base.

## Test infrastructure

The first full run stopped after 2,053 passes. Docker timed out creating Ryuk while
workers built the image again. The next two starts conflicted with the unstarted helper.
- [x] Reuse the isolated build from PR 194 for the concurrent image tests.
- [x] Verify worker ownership, cleanup and the full suite with the UBI image.

The full runtime passed Trivy with vulnerability and secret scanning enabled. Trivy
reported a memory-use warning for a 12 MB TensorFlow header. No files were excluded.
The offline read-only smoke test loaded OpenCV, SQLite and TensorFlow as UID 10001
and found 148 trusted roots. The old runtime failed the pin test, and the new pin passed.

Four ownership checks failed before image reuse. All 190 focused checks passed after
the change. Full make check passed 2,085 tests with 96.69% coverage and removed its
unique tag. The CI image scan will verify the final image with the test changes included.
