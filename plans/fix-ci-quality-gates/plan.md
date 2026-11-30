# Restore passing CI

## Goal

PR checks pass on `main` again, and every CI install is reproducible.

## Approach

Fix the cause (a stale lockfile and floating tool versions) instead of patching each open PR.

## Steps

- [x] Pin tools, actions, images and Python dependencies; install with `--locked`
- [x] Fix ruff lint and format findings without suppressions
- [x] Remove the daily schedule and publish only pushed commits or releases
- [x] Rename the CI workflow file so GitHub registers it again
- [ ] Require the CI and Quality Gates checks on `main` once they have all run
- [ ] After merge: update the open bot PRs and pick Renovate or Dependabot

## Decisions

- No schedule: GitHub disables scheduled workflows after inactivity, which also stopped PR checks.
- The workflow file is `ci-pipeline.yml` because runs of the old `ci.yml` stayed queued with no jobs
  after it was re-enabled.
- No `features.json` entry: the file uses a different schema from the one this entry would need.
