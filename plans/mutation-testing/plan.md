# Mutation testing

Goal: `make mutation` (pinned mutmut) fails on any undetected mutant, locally and in CI.

Approach: run mutmut from `apps/api` so mutant names match imports; mutate the guarded API modules;
`scripts/check_mutation.py` gates on mutmut's exported counts.

- [x] Pin mutmut, configure it, add gate script, `make mutation` and a CI job
- [x] First run; confirm mutants map to tests
- [x] Kill every surviving mutant (595 of 595; none excluded)
- [x] `make check` green locally; CI on the pull request

Open question: whether to make the CI job a required status check (branch protection change).

Not yet mutated: routers, `EpochProgressCallback`, other packages.
