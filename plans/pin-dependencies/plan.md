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
- [ ] Renovate does not update the Python patch versions or CDN versions and hashes.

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

## Inter 5.3.2

- [x] Reproduce the stale font in PR #201 and compare the regenerated assets with a fresh build.

The locked build changed only the Inter WOFF2. A clean build matched
the updated assets and npm audit passed. Chromium loaded the committed
stylesheet and font at weights 100, 400, 700 and 900 in isolation.
The dashboard fixture timed out importing TensorFlow and Keras before
rendering. The repository check stopped at the open Pillow audit.
