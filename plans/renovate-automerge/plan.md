# Renovate with auto-merge

Goal: Renovate raises every dependency update under the shared policy and merges minor and patch ones once CI passes.

- [x] The original `renovate.json` extended `local>jtrull101/agentic-config:renovate-policy`.
- [x] That preset is private and this repository is public, so Renovate stopped (issue 114). The policy
  now lives in the public `jtrull101/renovate-config`; `renovate.json` extends
  `github>jtrull101/renovate-config:renovate-policy` (test first: 1 failed).
- [x] Renovate runs again: issue 114 closed and it raised 187 and 188 (2026-12-18).
- [x] No `.github/dependabot.yml`.

Decisions: the policy lives in one preset for every repo (owner, 2026-12-01); moved from the private
agentic-config to the public renovate-config on 2026-12-17 (owner).
