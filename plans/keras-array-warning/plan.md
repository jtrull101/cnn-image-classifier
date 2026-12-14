# Remove the Keras `__array__` warning filter

## Goal

Delete the last `filterwarnings` ignore in `pyproject.toml` by fixing its cause. Backlog item 5 of
`plans/next-work/plan.md`.

## Steps

- [x] Reproduce: with the filter removed, 3 tests fail with the DeprecationWarning raised in
  Keras's `convert_to_numpy` when a model is saved (Keras 3.15.0, TensorFlow 2.22.0)
- [x] Cause: TensorFlow's variable `__array__` takes no `copy` argument, and TensorFlow 2.22.0 is
  the latest release. Keras 3.16.0 no longer makes that call
- [x] Upgrade `keras` to 3.16.0 (TensorFlow requires `keras>=3.12.0`) and remove the filter
- [x] One trainer test gave `EarlyStopping` a bare Mock patience; Keras 3.16 validates it, so the
  mock now has a real value
- [x] `make check` green locally

## Decisions

- Upgrade rather than work around: nothing in our code raises the warning.
