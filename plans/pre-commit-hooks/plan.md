# Pre-commit hooks

## Goal

A commit is blocked when code is unformatted, fails lint, or stages a secret.

## Approach

- The hook is committed at `.githooks/pre-commit`; `make install-hooks` sets `core.hooksPath` to it.
  The old installer copied a script into `.git/hooks`, which does not exist in a worktree
  (`.git` is a file there), and the copy went stale.
- It runs `make format-check` (report only, so unstaged edits are never rewritten), `make lint` and
  `gitleaks git --staged`. All three always run so one pass lists every finding. A missing gitleaks fails.
- The hook does not run tests or the type check: those stay in `make check` and CI, to keep commits fast.

## Steps

- [x] Tests first (`tests/unit/test_git_hooks.py`, fake tools; `tests/integration/test_pre_commit_secret_scan.py`, real gitleaks)
- [x] `.githooks/pre-commit`, `format-check` target, installer using `core.hooksPath`
- [x] Remove `scripts/pre-commit` (unused copy)
- [x] `AGENTS.md`

## Decisions

- Mutation testing: inapplicable, the hook is shell and the mutation tool covers Python modules.
- Stress, chaos, load: inapplicable, a local one-shot script with no service behind it.
