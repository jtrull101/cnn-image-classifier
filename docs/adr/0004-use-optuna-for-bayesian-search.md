# 4. Use Optuna for Bayesian search

## Context

The `bayesian` optimizer is offered in the web UI, the CLI and the API, and the docs call it the
most efficient one. Optuna was not a dependency, so it quietly ran random search. With Optuna
installed it still never learned, because no trial result was reported back to the study.

## Decision

Optuna 5.1.0 is a dependency of the training package, and `BayesianOptimizer` reports each trial's
validation accuracy to its study. There is no fallback to random search; a missing Optuna is an
import error. Optuna is MIT-licensed and adds one new package, `colorlog`.

## Consequences

- Choosing `bayesian` now runs a real Bayesian search.
- A failed trial reports accuracy 0.0 to the study, so the sampler learns to avoid what failed.
- The optimizer takes an optional `seed` to repeat a search.
