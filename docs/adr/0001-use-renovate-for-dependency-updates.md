# 1. Use Renovate for dependency updates

## Context

Every dependency is pinned to an exact version, and CI installs with `uv sync --locked`, so an update
bot has to change `uv.lock` together with each `pyproject.toml`. Some versions must also move
together: the uv image and the uv version CI installs, and pandas with pandas-stubs.

## Decision

Use Renovate, configured in `renovate.json`, and remove the Dependabot configuration.

## Consequences

- One configuration covers Python, GitHub Actions and Docker images, including related-version groups.
- The Python image is limited to versions allowed by `requires-python`; widen both together.
- The Renovate GitHub app must stay installed on the repository.
