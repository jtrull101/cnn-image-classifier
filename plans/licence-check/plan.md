# Licence check in CI

## Goal

Fail the build when a locked dependency's licence is not allowed, so the project stays safe to
open source. Backlog item 4 of `plans/next-work/plan.md`.

## Steps

- [x] Tests first: expression, classifier and legacy-field parsing, exceptions, stale exceptions
- [x] `scripts/check_licences.py` (lock via `uv export`, licences from PyPI per pinned version)
- [x] `scripts/licences.sh`, `make licenses`, step in `scripts/security.sh`
- [x] Removal tried for `text-unidecode`, `namex`, `wrapt`: none removable (pytest-playwright,
  Keras, TensorFlow need them), so they are allowed by name with reasons
- [x] Docs
- [ ] `make check`, CI green

## Decisions

- Read PyPI metadata instead of an installed environment: the Security Scan job installs nothing,
  and the data is for the exact pinned version.
- Fail closed: parentheses, `WITH` and prose licences count as not allowed.
- A named exception that is no longer needed fails, so exceptions cannot go stale.
