# Require Python 3.12 or later

Goal: let Renovate raise `numpy` to 2.5, which needs Python 3.12, without ignore rules.

- [x] `requires-python = ">=3.12,<3.14"` in every package; relock.
- [x] CI smoke matrix 3.12 and 3.13; Pyright 3.12; docs and Renovate description updated.
- [x] ADR 0006 supersedes ADR 0003.
- [ ] Remove the required check "Smoke Tests - Python 3.11" from `main`'s branch protection (needs the user's approval), then merge.

Decisions:

- Raise the minimum rather than ignore numpy 2.5: ignores are not allowed, and 3.11 is the oldest supported version.
