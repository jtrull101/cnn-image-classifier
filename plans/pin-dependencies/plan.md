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
- [ ] Debian packages in the API image are not pinned, and the build runs `apt-get upgrade`. Pinning
  `apt` versions breaks when Debian removes a version; a snapshot mirror would allow it.
- [ ] Renovate does not update the Python patch versions or script integrity hashes.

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
