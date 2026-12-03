# Typed training metrics

Goal: `TrainingStatusResponse.current_metrics` and `final_results` are named schemas in the OpenAPI
spec, so generated clients get typed models. Requested by health-scan-ai, which generates a Java
client from `apps/api/openapi.json`.

- [x] Failing tests: results are typed and missing scores stay `None`; spec has named, closed, nullable-number schemas.
- [x] `TrainingMetrics` and `TrainingResults` (frozen, extra keys forbidden); `_final_results` builds the results.
- [x] `make openapi` regenerated the spec.

Decisions:

- A score the trainer did not report is `None`, not 0 as before.
- `TrainingResults` also exposes `train_loss`, `val_loss` and `test_loss`, which the trainer already produces.
- `TrainingMetrics` uses the Keras per-epoch keys the orchestrator reads. Nothing fills `current_metrics` yet (there is no per-epoch callback), so it is still `null` in responses. Feeding it comes with the job-events work.
- No best-epoch field: the trainer does not produce one.
- `DatasetInfoResponse.class_distribution` stays a `dict[str, int]`: class names are the keys, so they cannot be a fixed model.
