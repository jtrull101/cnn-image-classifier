# Fix API training jobs failing after training

## Goal

An API training job that trains successfully finishes as completed and reports the saved model.

## Cause

The router called `config.model_path()`, which no config class defines. A unit test mocked the
method, and `reportAttributeAccessIssue = false` hid the type error.

## Steps

- [x] Reproduce with an end-to-end test that uses no mocks
- [x] Have `Trainer` and `TrainingOrchestrator` return the saved model path
- [x] Use that path in the router, and limit the unit test's mock to the real config class
