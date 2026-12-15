# Next work, in order

Taken one at a time; each gets its own `features.json` entry and plan when it starts.

- [x] 1. Health Scan AI PR #69: show the Playwright E2E failure is pre-existing (rerun on their `main`)
- [x] 2. Trim unused CUDA libraries (`nvshmem`, `nvcc`) from the image, about 1 GB; re-prove GPU training and prediction
- [x] 3. Cut CI cost: every `uv sync` pulls about 5 GB of CUDA wheels
- [x] 4. Licence check in CI (#166): `text-unidecode`, `namex`, `wrapt` and the NVIDIA packages are allowed by name
- [x] 5. Keras warning (#167: Keras 3.16.0 no longer raises it, filter removed): `pyproject.toml` `filterwarnings` still ignores "`__array__` implementation doesn't
  accept a copy keyword" from `keras.src.backend`. That is a suppression, so remove it by fixing the
  cause (a Keras or NumPy release that accepts `copy`, or stop calling the code path), not by keeping it.
- [x] 6. Remote branch cleanup: 57 branches deleted with approval on 2026-12-14; `feat/dynamic-models` kept for the owner to decide
- [ ] 7. Audit gaps, one PR each:
  - [x] problem+json errors (#170)
  - [x] typed job stores (#172)
  - [x] structured logs with trace IDs (#173; OpenTelemetry still to do)
  - [x] `/v1` versioning with cursor pagination (#174)
  - [x] TypeScript/Angular SDK generation with `oasdiff` (#175)
  - [x] pre-commit hooks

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

Done 2026-12-14: the 57 branches with merged or closed PRs were deleted with the owner's approval.
`feat/dynamic-models` remains: three commits (CUDA support, `ty` adoption with quality gates, contributor
guidelines) from 2026-05-31 and 2026-06-06 that were never merged, and `main` has no `ty` setup.
