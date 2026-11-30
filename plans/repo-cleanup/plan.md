# Repository cleanup

## Goal

No open TODOs, and instructions and `make` targets that match the repository.

## Steps

- [x] Test and fix the `Makefile`: generated help, working test targets, no missing paths
- [x] Merge the agent instructions into `AGENTS.md` and import it from `CLAUDE.md`
- [x] Remove outdated commands from the READMEs
- [x] Remove the dependency TODO in `test_orchestrator.py`
- [x] Turn `features.json` into an index of features

## Decisions

- `AGENTS.md` is the single source because more tools read it.
- `training` may depend on `config`; that is the package order, so the test keeps real configs.
- The help script is Python rather than awk, so it needs no Unix tools.
- The Windows branch of the `Makefile` was removed: four of its five scripts did not exist.
