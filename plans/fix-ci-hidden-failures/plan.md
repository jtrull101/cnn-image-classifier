# Stop the coverage tooling and CI from hiding failures

Goal: a broken coverage step or upload fails the run instead of passing silently.

- [x] Failing tests: the coverage script and the workflows.
- [x] `scripts/run_coverage.sh` stops on a failed combine or report, and fails when no coverage data exists.
- [x] The Codecov upload is removed from the manual full-suite job.
- [x] The coverage comment step gets `pull-requests: write`.

Decisions:

- Codecov is removed, not set to fail: the repository has no `CODECOV_TOKEN`, nothing else uses Codecov, and the upload never worked. The PR comment and the 80% gate in PR Checks stay. To bring Codecov back, add the token and a step with `fail_ci_if_error: true`.
- Left alone: `|| true` in `make install-playwright`, a best-effort download of browser libraries for minimal systems.
