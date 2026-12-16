# Remove warning suppressions

## Goal

No ignored lint rules, disabled type reports, inline suppression comments or test warning filters.

## Steps

- [x] Remove Ruff per-file ignores and `noqa` comments
- [x] Re-enable both Pyright reports and remove `type: ignore` comments
- [x] Remove the `pytest_sessionfinish` warning filter
- [x] Make warnings errors, remove three of the four filters and fix what raised them
- [x] The last Keras filter is gone (`plans/keras-array-warning`, #167); only `error` remains.

## Decisions

- Imports that register database models are now used (`PredictionHistory.metadata`).
- `optuna` is not a dependency, so it is looked up with `importlib` at run time.
- Removed the Windows exit-handler workaround along with the warning filter in the same hook.
- `filterwarnings` starts with `error`, so a new warning fails the test that raised it.
