# 2. Renovate merges minor and patch updates under the shared policy

## Context

ADR 0001 moved updates to Renovate, but every update PR still waited for a manual merge. The same
policy now applies to every repository, kept in one preset in the public `renovate-config` repository.

## Decision

`renovate.json` extends `github>jtrull101/renovate-config:renovate-policy` and keeps this repository's
own rules (pinning, the Python and pytest limits, the uv and pandas groups). Under the policy,
Renovate waits a week after a release, squash-merges minor, patch, digest and pin updates once every
check passes, and holds majors for approval on the dependency dashboard.

## Consequences

- Routine updates land without a manual merge, gated on the same CI.
- The grouped Python minor and patch updates merge as one PR.
- Changing the policy is one change in `renovate-config`, not one per repository.
- The preset is public because the Mend Renovate app gives a public repository no access to a private
  one: from 2026-12-01 to 2026-12-17 Renovate raised no updates here ("Cannot find preset's package",
  issue 114) while it extended a preset in the private `agentic-config`.
