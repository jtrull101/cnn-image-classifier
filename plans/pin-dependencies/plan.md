# Pin every dependency

Audit of every place a dependency is declared. Already exact: Python packages (`==`, `uv.lock`,
`hatchling`), base and service images (tag and digest), `uv`, GitHub Actions (commit SHA), the
scanner tools in `scripts/security.sh`.

- [x] CI runs on `ubuntu-24.04`, not `ubuntu-latest`.
- [x] CI installs exact Python patch versions (3.12.16, 3.13.18); the matrix keeps its job names via
  `minor`, because they are required checks.
- [x] External scripts have exact versions and SHA-512 integrity hashes.
- [x] `make ui-assets` builds local CSS and copies the Latin Inter variable font and licences.
  Tailwind reads templates, JavaScript and the HTML fragments in Python routers. Regenerate when classes change.
  Autoprefixer supplies current browser data. The app CSP permits local styles and fonts.
- [x] Automate Python patch updates in CI and the gRPC build within each supported minor.
- [x] Verify extraction with Renovate and reject cross-minor updates.
- [x] Pair CDN versions with SHA-512 integrity updates through Renovate's HTML manager.
- [x] Check browser execution, integrity failures and CSP restrictions.

## Python patch updates

Keep 3.12 and 3.13 separate so updating one patch cannot replace a supported
matrix line. The Renovate python-version datasource covers the matrix,
explicit uv installs and both gRPC build targets. The Docker manager retains
ownership of image tags and digests.

Renovate 44.239.1 validated the configuration and extracted 12 pins.
Five regression cases failed before configuration. All 33 pinning tests and
2,149 full-suite tests then passed. Three isolated configuration mutations
removed the Makefile match, crossed minors or allowed prereleases. Each
failed its intended test. This configuration adds no runtime traffic or
dependencies requiring stress, chaos or load tests. Hosted update proposals
remain unverified until Renovate reads the merged configuration.

## Script integrity

The Renovate HTML manager reads cdnjs script URLs and their integrity attributes
together. Keep each release pinned. Allow only the three library directories
in the external script policy. HTMX and Alpine matched the previous bytes.
The Chart.js distribution matched after removing the jsDelivr header comment.
Each SHA-512 value matched both the downloaded script and cdnjs metadata.

Renovate 44.239.1 extracted all three versions and hashes. Three tests failed
before the change. The 30 focused tests and all 59 Chromium cases passed.
Chromium checked runtime versions and rejected a mismatched hash. Isolated
changes to the digest, host and refresh setting each failed a guard test.
The asset rebuild matched and npm audit found no vulnerabilities. After Docker
timeouts during the first build, the cached build passed all 2,146 tests
with unchanged timeouts and concurrency. Hosted
updates remain unverified until Renovate reads the merged configuration.

## Debian library stage

- [x] Resolve the OpenCV dependencies and base updates using signed Debian snapshot metadata.
- [x] Lock every archive and its SHA-256 and install without network access.
- [x] Verify regeneration, malformed pins and integrity rejection.
- [x] Confirm runtime imports and the full suite after the Makefile fix and Docker teardown timeouts.

Refresh with `make debian-lock DEBIAN_SNAPSHOT=YYYYMMDDThhmmssZ` using a recent
UTC snapshot with valid signed metadata. The 20261219T000000Z snapshot produced
53 archives twice with identical hashes. APT rejected a corrupted digest.
All 215 focused tests passed. The Debian branch passed 2,149 tests.

## Combined verification

- [x] Run `make check` and `make test-e2e` on the combined branch.
- [ ] Verify hosted Renovate proposals after merge.

At `6ac94a26`, all 2,156 tests passed with 96.78% coverage and all 59 Chromium
tests passed. The runtime loaded native libraries, found trusted roots and
contained no shell or package manager. Strict Renovate validation passed.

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
