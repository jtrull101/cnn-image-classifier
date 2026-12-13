# Restore the uv dependencies once per CI job

Measured on the CI run for #161: "Install uv" 86 s and "Cache UV dependencies" 71 s in each uv job.
`astral-sh/setup-uv` caches `~/.cache/uv` by default, and the jobs also run their own `actions/cache`
for `.venv` and `~/.cache/uv`, so the same 3.6 GB came back twice. The repository's caches totalled
21.4 GB against GitHub's 10 GB limit, so entries were evicted and rebuilt.

- [x] Test first: a job that caches `~/.cache/uv` itself must set `enable-cache: false` on setup-uv (4 jobs failed)
- [x] Set it in those four jobs; the four jobs with no manual cache keep setup-uv's
- [x] Compared on the PR run against #161's:

  | Job | Before | After |
  |---|---|---|
  | Smoke Tests - Python 3.13 | 194 s | 85 s |
  | Smoke Tests - Python 3.12 | 134 s | 93 s |
  | E2E Browser Tests | 157 s | 136 s |
  | Mutation Tests | 200 s | 189 s |

  "Install uv" went from 86 s to 1 s in Smoke 3.13.
