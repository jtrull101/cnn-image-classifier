# Tag every published image with its commit

Only `latest` was published from `main`; semver tags exist only for GitHub releases. Consumers that
pin by tag and digest (Health Scan AI's dependency check rejects `latest@sha256:...`) need an exact
tag.

- [x] Test: the metadata step adds `type=sha,format=long` and keeps `latest`
- [x] Add `type=sha,format=long` to `publish.yml`; the tag is `sha-<40 hex characters>`
- [x] The publish run pushes `sha-<commit>` tags. Health Scan AI's `main` does not reference the
  image yet.
