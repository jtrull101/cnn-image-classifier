# Renovate with auto-merge

Goal: Renovate raises every dependency update under the shared policy and merges minor and patch ones once CI passes.

- [x] `renovate.json` extends `local>jtrull101/agentic-config:renovate-policy`.
- [x] No `.github/dependabot.yml`.

Decisions: the policy lives in agentic-config, one preset for every repo (owner, 2026-12-01).
