# Next work, in order

Taken one at a time; each gets its own `features.json` entry and plan when it starts.

- [x] 1. Health Scan AI PR #69: show the Playwright E2E failure is pre-existing (rerun on their `main`)
- [x] 2. Trim unused CUDA libraries (`nvshmem`, `nvcc`) from the image, about 1 GB; re-prove GPU training and prediction
- [ ] 3. Cut CI cost: every `uv sync` pulls about 5 GB of CUDA wheels
- [ ] 4. Licence check in CI (open: `text-unidecode`, `namex`, free-text licences)
- [ ] 5. Keras warning: `pyproject.toml` `filterwarnings` still ignores "`__array__` implementation doesn't
  accept a copy keyword" from `keras.src.backend`. That is a suppression, so remove it by fixing the
  cause (a Keras or NumPy release that accepts `copy`, or stop calling the code path), not by keeping it.
- [ ] 6. Remote branch cleanup, needs approval before any delete (see below)
- [ ] 7. Audit gaps, one PR each: structured logs with trace IDs, problem+json errors, typed job stores
  (no `dict[str, Any]`), `/v1` versioning with cursor pagination, SDK generation with `oasdiff`,
  pre-commit hooks

## Remote branch cleanup

58 remote branches (not counting `docs/next-work`, this plan's own). Every one except `feat/dynamic-models` has a merged or closed PR:

| Group | Count | Basis |
|---|---|---|
| `build/*`, `chore/*`, `fix/*` with a merged PR | 18 | Squash-merged, so git shows them as unmerged but the PR is merged |
| `dependabot/*` | 12 | Closed; Dependabot is replaced by Renovate |
| `renovate/*` | 26 | Closed |
| `copilot/implement-comprehensive-testing` | 1 | PR #3 closed |
| `feat/dynamic-models` | 1 | **No PR, last commit 2026-06-06: inspect before anything else** |

Deleting branches is outward-facing: list them to the user and delete only what they approve.
