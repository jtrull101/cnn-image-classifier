# Tag every published image with its commit

Only `latest` was published from `main`; semver tags exist only for GitHub releases. Consumers that
pin by tag and digest (Health Scan AI's dependency check rejects `latest@sha256:...`) need an exact
tag.

- [x] Test: the metadata step adds `type=sha,format=long` and keeps `latest`
- [x] Add `type=sha,format=long` to `publish.yml`; the tag is `sha-<40 hex characters>`
- [x] The publish run pushes `sha-<commit>` tags. Health Scan AI's `main` does not reference the
  image yet.

## Match the commit that passed CI

A main push may land while CI for an earlier commit is running. The published
image and revision label must identify the commit whose CI run succeeded.

- [x] Reproduce the missing checkout and metadata revision selection.
- [x] Pin workflow-run builds to the tested commit and keep release semver tags.
- [x] Verify the workflow, late CI completion and release behavior.
- [ ] Confirm hosted publication after merge. Do not trigger a registry write during testing.

The initial tests failed on checkout selection, revision labels and the
publication gate. The pinned metadata action rejected a detached Git
checkout in a local probe. Use the checkout commit output for the CI tag
and OCI revision label. Keep release metadata in workflow context.

| Check | Result |
| --- | --- |
| Unit and negative | 37 workflow tests passed. Actionlint passed. |
| Local integration and positive | The pinned metadata action used a detached test commit and loopback repository metadata. A current CI run produced the SHA tag and latest. A release produced 1.2.3, 1.2, the SHA tag and latest. |
| Delayed completion | When the event's main SHA had advanced, the action emitted only the tested SHA tag with the matching revision label. This does not order concurrent registry writes after dispatch. |
| Mutation | All 11 local changes to source selection, tags, labels, build inputs and gates were detected. |
| Stress, load and chaos | Inapplicable to static publication rules. No service or retry policy changed. |
| Full check | Gitleaks passed. The dependency audit stopped on Pillow 13.0.0, CVE-2026-137940. |

No image was pushed. Verify the hosted image tag and revision against
the triggering CI commit after merge.
