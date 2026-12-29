# Automatic branch CI

Run the existing CI push jobs on every branch, including nested feature names.
Keep tag releases, PR destinations and manual full-suite dispatch separate.

- [x] Reproduce missing checks on feature branches.
- [x] Match every branch with the GitHub Actions recursive wildcard.
- [x] Verify trigger tests and observe a nested branch push in Actions.
- [ ] Verify the gRPC branch after publication.

[Dashboard run 52396094090](https://github.com/jtrull101/cnn-image-classifier/actions/runs/52396094090)
started automatically on fix/dashboard-integration at 04c09186. Eight jobs
passed, including Docker startup and image tests. The manual suite stayed
idle. The security job failed on Pillow 13.0.0 (CVE-2026-137940).

The old push filter matched only main and develop. The regression test
failed on both feature branches before the change. The recursive branch
filter includes nested names and leaves tags to release workflows.
The workflow tests and actionlint passed locally. PR destinations and
manual dispatch stayed unchanged. No runtime service or capacity changed,
so load, stress and fault injection do not apply. Restoring the original
filter reproduces the failing test. The local full check still stops at
the Pillow audit.

### Fork concurrency

- [x] Reproduce shared cancellation groups for distinct PRs with equal branch names.
- [x] Scope PR cancellation by workflow, event type and PR number.
- [x] Verify manual and push runs retain independent run IDs.

The old group used head_ref, which is identical for same-named branches
in different forks. PR numbers distinguish contributors. Event names prevent
a run ID colliding with a PR number. The workflow test rejected substitutions
of head_ref, a push ref, and disabled cancellation. Hosted execution remains
pending publication.

### Manual runner image reuse

- [x] Reproduce the missing prebuilt classifier image in the manual full suite.
- [x] Build once before starting pytest and pass the same runner-local image
  to all fixtures without changing test selection or coverage.
- [ ] Verify workflow structure, actionlint, and runner behavior.

The new manual workflow test failed without the prebuild. The manual
job now runs make test-image, verifies the image exists and shares it
through CLASSIFIER_CHECK_IMAGE. This retains all tests in the single
coverage report. The Make dry run resolved the same tag. Actionlint
and 282 workflow, isolation and Make tests passed. Hosted verification
is pending publication. No runtime load, stress or chaos behavior changed.
