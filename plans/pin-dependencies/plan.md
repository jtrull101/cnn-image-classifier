# Pin every dependency

Audit of every place a dependency is declared. Already exact: Python packages (`==`, `uv.lock`,
`hatchling`), base and service images (tag and digest), `uv`, GitHub Actions (commit SHA), the
scanner tools in `scripts/security.sh`.

- [x] CI runs on `ubuntu-24.04`, not `ubuntu-latest`.
- [x] CI installs exact Python patch versions (3.12.16, 3.13.18); the matrix keeps its job names via
  `minor`, because they are required checks.
- [x] Browser assets: `daisyui@4` is now `4.12.24`; every CDN script and stylesheet has a
  `sha384` integrity hash, except Tailwind's.
- [ ] Tailwind's CDN sends no CORS header, so it is pinned to 3.4.17 but cannot carry a hash;
  self-hosting a built stylesheet would fix it.
- [ ] Google Fonts CSS (Inter) cannot be pinned; self-hosting the font would.
- [ ] Debian packages in the API image are not pinned, and the build runs `apt-get upgrade`. Pinning
  `apt` versions breaks when Debian removes a version; a snapshot mirror would allow it.
- [ ] Renovate does not update the Python patch versions or CDN versions and hashes.
