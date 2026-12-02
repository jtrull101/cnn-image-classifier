# Finish the Bayesian optimizer

Goal: the `bayesian` option runs a real Bayesian search instead of random search.

- [x] Reproduce: with Optuna installed, a recorded result left its trial `RUNNING` with no value.
- [x] Failing tests for suggestions, reporting results, unknown trials and learning.
- [x] Add Optuna 5.1.0; report each result to the study; drop the silent fallback.
- [x] An orchestrator test runs the real optimizer through the optimization loop.
- [x] Document it (ADR 0004, quick start).

Decisions:

- Finish the feature rather than remove it: the UI, CLI, API and docs all offer it, and removing it would break the API.
- The old fallback called the abstract base method and returned `None`, so it never worked either.
