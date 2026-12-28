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
- [ ] Automate updates for remaining CDN versions and integrity hashes.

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
