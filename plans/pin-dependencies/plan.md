# Pin every dependency

Audit of every place a dependency is declared. Already exact: Python packages (`==`, `uv.lock`,
`hatchling`), base and service images (tag and digest), `uv`, GitHub Actions (commit SHA), the
scanner tools in `scripts/security.sh`.

- [x] CI runs on `ubuntu-24.04`, not `ubuntu-latest`.
- [x] CI installs exact Python patch versions (3.12.16, 3.13.18); the matrix keeps its job names via
  `minor`, because they are required checks.
- [x] External scripts have exact versions and SHA-384 integrity hashes.
- [x] `make ui-assets` builds local CSS and copies the Latin Inter variable font and licences.
  Tailwind reads templates, JavaScript and the HTML fragments in Python routers. Regenerate when classes change.
  Autoprefixer supplies current browser data. The app CSP permits local styles and fonts.
- [x] Resolve the OpenCV dependencies and base updates using signed Debian snapshot metadata.
- [x] Lock every archive and its SHA-256 and install without network access.
- [x] Verify regeneration, malformed pins and integrity rejection.
- [x] Confirm runtime imports on a read-only root with networking disabled.
- [ ] Complete make check when the Pillow dependency audit passes.

Refresh with `make debian-lock DEBIAN_SNAPSHOT=YYYYMMDDThhmmssZ` using a recent
UTC snapshot with valid signed metadata. The 20261219T000000Z snapshot produced
53 archives twice with identical hashes. APT rejected a corrupted digest.
On 6128425b, two resolutions of 20261227T000000Z produced byte-identical
locks with the same 53 versions and digests as December 19. All 570 root
unit tests passed. The image installed the archives with networking disabled.
Image 826fbf87f19a imported OpenCV 5.1.0, TensorFlow 2.22.0, gRPC 1.76.0
and the API on a read-only root with tmpfs at /tmp and no network.
The audit stopped make check at Pillow 13.0.0 (CVE-2026-137940).
- [x] Configure Renovate for both Python patch lines in the CI matrix and direct uv installs.
- [ ] Verify the next hosted Renovate patch proposal.
- [x] Refresh script integrity hashes when the locked npm assets change.

Renovate 44.239.1 validated the configuration and extracted nine pins in
ci-pipeline.yml and one in pr-checks.yml. Its version matcher accepted a
later patch and rejected the next minor for each pin. Eight tests failed
before the change. The 583 root unit cases now pass, including checks for
comments, expressions, incomplete versions and release candidates. Pyright
passed. No runtime code, workload or service changed, so stress, load,
chaos and runtime mutation tests do not apply to this configuration.
The Pillow audit still stops make check.

## Browser assets

- [x] Remove both exceptions from the template integrity test.
- [x] Compile Tailwind and ship Inter and daisyUI locally to satisfy the existing CSP.
- [x] Verify reproducible builds and the template tests.

Use a separate npm lockfile so UI tooling stays outside the Python runtime.
Unit and negative checks reject unpinned tags. Integration and positive checks
rebuild the committed assets. No new runtime logic, service or capacity limits
require stress, chaos, load or mutation testing.

- [x] Verify dashboard CSS and Inter in Chromium with a temporary SQLite database.
  The default Alembic path failed from the repository root. The fixture now shares
  the server's temporary directory with its database. All eight dashboard tests passed.
- [x] Compile utilities in the history and analytics responses. Both fragments failed the
  stylesheet test before adding the router sources and using the dashboard theme.
- [x] Compare a fresh build with the committed directory. The in-place build missed
  untracked generated files and retained stale ones.

## Offline dashboard scripts

- [x] Reproduce the prediction failure with third-party scripts unavailable.
- [x] Ship the pinned scripts and licences through the existing UI asset build.
- [x] Verify integrity, CSP, offline operation, clean regeneration and browser stability.

A blocked external script request reproduced the missing Alpine global.
After local packaging, Chromium still reported ERR_NETWORK_CHANGED for
three loopback scripts on navigation 25 of the stress test. Linux hosts
with network churn can run make test-e2e-isolated after installing the
locked dependencies and Chromium. It needs unprivileged user and network
namespaces and iproute2. Only the private loopback device is brought up.

The Alpine 3.13.5 npm package omits its [MIT licence](https://github.com/alpinejs/alpine/blob/v3.13.5/LICENSE.md).
The build copies the matching licence from scripts/ui. The Chart.js UMD
file comes directly from npm and uses its own SHA-384 digest. Both other
scripts match their previous hashes. Keep the hashes in base.html aligned
with the assets when updating dependencies.

| Coverage | Evidence |
| --- | --- |
| Unit, positive and negative | 221 Makefile and dependency cases passed. A fresh build and all 13 wheel assets matched. |
| Integration and chaos | Blocking external HTTPS requests failed before local packaging and passed afterwards. |
| Stress | Ten single-worker runs each passed 60 cases including 100 fresh browser contexts. |
| Load | Sustained throughput and parallel browser coverage remain unverified. |
| Mutation | Changing one byte in each of three temporary script copies failed all three digest checks. Full mutation coverage remains open. |

The ordinary host-network run failed on pass five. The ten successful
runs used isolated loopback. CI namespace availability is unverified.
The full check stopped at the Pillow 13.0.0 advisory before the test stage.

### Parallel browser startup

- [x] Restore the shared pytest worker settings without changing the 120 s deadline.
- [x] Bind one loopback listener per worker and hand it directly to Uvicorn.
  A single health request waits for startup on that same listener.
- [x] Verify the reserved port at startup and closure at teardown.
- [ ] Verify sustained throughput and the full stability sequence.

The Makefile regression failed on the xdist override. The integration
regression failed because Uvicorn received no reserved listener. With
the fix a competing bind failed with EADDRINUSE and shutdown closed the
socket. All 194 Makefile cases and the real listener test passed. The
shared browser cache lacked revision 1255. A private installation of the
pinned Chromium shell passed 60 cases on isolated loopback with four
workers, including 100 cold navigations and the offline script check.
Ruff, Pyright and gitleaks passed. The full check stopped at the Pillow
advisory. No production code changed. Fixture mutation remains unverified.

### Startup failure and script load

- [x] Reproduce the queued health request timing out after application startup failed.
- [x] Propagate the worker failure, verify port cleanup and run both real listener cases.
- [x] Exercise 100 rounds of three concurrent uncached script reads using the page's
  integrity attributes. Require status 200, nonempty responses and each round
  within the existing 15 s browser budget.
- [ ] Verify the repeated full suite after the Pillow audit clears.

The failed lifespan originally left a thread error and a health timeout.
Closing the listener on worker exit now releases queued requests. Both
healthy and fault cases passed. Temporary mutations that discarded the
exception cause or released the listener before handoff each failed the
corresponding test. These targeted faults do not constitute full mutation
coverage. All 61 browser tests passed with four workers on private loopback,
including 100 fresh contexts. There is no separate throughput target for
the dashboard. Formatting, lint, types and secret scanning passed. The
dependency audit stopped make check at CVE-2026-137940.

### Parallel browser stability at 21d2844a

- [x] Run the complete browser suite on isolated loopback ten times with
  four workers. All 610 cases passed, including 1,000 fresh contexts and
  3,000 uncached script reads. No run was retried.

| Run | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Seconds | 25.87 | 26.09 | 25.98 | 26.16 | 26.34 | 26.39 | 25.90 | 26.28 | 26.38 | 26.09 |

These runs used the pinned Chromium shell 1255 on Linux. The ordinary
host network and the full repository stability sequence remain unverified.

### Combined dependency verification

Merged the locked dashboard scripts at 403b2fe5 with the Debian lock and
Renovate rules at 0d73afd5. A fresh make ui-assets build matched all files.
All 599 root and listener tests passed. The initial isolated browser run
lacked Chromium. After make install-playwright supplied the pinned browser,
all 61 cases passed over isolated loopback. The Pillow audit blocked make check.

### Refresh the dashboard after an npm update

Run `make ui-refresh` after reviewing a UI lockfile change. Review the
generated assets, licences and base.html together. CI still builds into
a fresh directory with `make ui-assets` and compares the committed files.
Renovate proposes npm updates. It does not commit the rebuilt files.

- [x] Reproduce the missing refresh command and verify all three script changes.
- [x] Reject missing and duplicate references and missing assets before writing.
- [x] Verify idempotence, read failures and all 30 generated mutations.
- [x] Check the regenerated dashboard over isolated loopback with four workers.

All 612 focused cases and 61 browser cases passed, including concurrent
script bursts and sustained reads. The refresh command is a local build
step with no service capacity target. Formatting, lint and types passed.
The full check stopped at the Pillow audit.

### Build UI assets without pre-existing output directories

- [x] Reproduce Makefile path failures on tracked files alone at b0a0e8e0.
- [x] Run npm copies, chart generation and mutation report checks from
  scripts/ui. Resolve the destination directory before changing directories.
- [x] Verify all 217 Makefile and image isolation checks in a clean copy.
  All 23 chart tests passed. A separate output directory matched every
  committed asset. A fresh mutation run killed 30 of 30 with no timeouts.

The complete check reached the Pillow audit and stopped. These recipes
run at build time only, so service stress, load and outage tests do not apply.

### Isolated workspace build in the API image

- [x] Reproduce an unguarded workspace build and host font cache inclusion.
- [x] Build workspace packages offline using hashed inputs from the lockfile.
- [x] Verify the production environment excludes build-only dependencies and local font caches.

Two regression cases failed before the fix. All 33 dependency tests now pass. An offline probe generated all 19 RPCs and removed the build tools. The isolated production image loaded all 19 RPCs without the host marker, Hatchling, editables or grpc_tools. Both make build-rpc and make grpc-check passed.
