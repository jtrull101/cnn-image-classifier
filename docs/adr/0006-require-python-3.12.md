# 6. Require Python 3.12 or later

Supersedes [3. Require Python 3.11.5 or later](0003-require-python-3.11.5.md).

## Context

`numpy` 2.5 needs Python 3.12 or later. With 3.11 supported, uv could not lock it, so every Renovate
PR for it failed, and the ignore rules that would hide that are not allowed. Python 3.11 is also the
oldest of the three CI versions.

## Decision

Every workspace package declares `requires-python = ">=3.12,<3.14"`. CI tests 3.12 and 3.13, and
Pyright checks against 3.12.

## Consequences

- Renovate can raise `numpy` to 2.5 and later.
- Python 3.11 is no longer supported; the Docker image already ran 3.13.
