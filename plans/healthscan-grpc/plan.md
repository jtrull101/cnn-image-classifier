# Trial gRPC for all HealthScanAI calls to the classifier

## Goal

Run HealthScanAI with gRPC as its only transport to the classifier, including health
and progress events. Keep the browser contracts and the classifier's public HTTP API
available to their other callers. Require an explicit rollout decision after the trial.

## Verified scope

The [Java services](https://github.com/jtrull101/health-scan-ai/tree/ebdc0b8/backend/src/main/java/com/canyouhearme/healthscan/classifier/services)
at HealthScanAI `ebdc0b8` use 17 distinct request/response operations and two event streams.
Compare with the [classifier contract](../../apps/api/openapi.json) at `9fbaa434` and
repeat the inventory before cutover. Cover every new call added during the trial too.

| Caller | Required operations |
|---|---|
| ClassifierModelService | Detailed health, list, discover, load, activate and unload models |
| ClassifierPredictionService | Classify one image and compare models |
| ClassifierDatasetService | List datasets including path lookup, inspect, start URL download, read download status and delete |
| ClassifierTrainingService | Start, read status, list and cancel jobs |
| ClassifierJobEventRelay | Stream training and download events, including current state and terminal outcomes |

## Delivery order

- [x] Inventory the current callers, including method references and the SSE relay.
- [ ] Agree on parity fixtures and numeric latency, throughput, resource and error budgets
  from a repeatable HTTP baseline. Use synthetic images and isolated workspaces.
- [ ] Define versioned `classifier.v1` Protobuf services with explicit request, response
  and error contracts. Pin Buf, protoc and plugins. Generate Python and Java bindings.
  Run lint, breaking checks against the base branch and generated diff checks in CI.
  Reserve removed names and numbers. Add Make targets for generation and verification.
- [ ] Implement the Python server using the same model, job and dataset state and
  authorization logic as FastAPI. Avoid a second model allocation or HTTP proxy.
  Prove detailed health, single prediction and one server stream first.
- [ ] Cover remaining operations, cursor semantics, upload limits, idempotent job
  starts, cancellation and typed gRPC failures. Preserve error privacy. Bound message
  sizes and stream image chunks where payloads exceed unary limits.
- [ ] Require mTLS and validate Keycloak service tokens in metadata. Preserve user
  and creator privileges. Set deadlines on every call, propagate trace context and
  record latency, status and active streams without logging credentials or images.
- [ ] In HealthScanAI replace generated HTTP calls and the SSE relay with generated
  Java stubs behind a single transport setting. Keep its browser WebSocket relay.
  Handle backpressure, disconnects and terminal events without polling.
- [ ] Exercise all 19 operations with only the classifier gRPC listener reachable.
  Assert zero REST, SSE and WebSocket attempts from the backend to the classifier.
  Include service health checks and audit new call sites. No automatic HTTP fallback.
- [ ] Compare the two runs, document results and rehearse explicit rollback by
  switching the whole client back before accepting new work. Never dual-submit jobs.
  Record the adoption decision and any remaining gaps.

## Acceptance tests

All implementation coverage is planned. A passing trial requires both repositories.

| Category | Scenario |
|---|---|
| Unit | Parameterize conversions, roles, deadlines, status codes and event ordering |
| Integration | Real Java client, Python classifier and Keycloak in isolated Testcontainers with mTLS and HTTP blocked |
| Positive | Match all 17 operation results and both event sequences against baseline fixtures |
| Negative | Reject invalid certificates, tokens, roles, paths, uploads and cursors. Check unknown jobs, cancellations and duplicate starts |
| Stress | Enforce upload and concurrency limits under saturation and slow stream consumers |
| Chaos | Use the shared framework for partitions, restarts, expired credentials and dropped streams. Prove recovery without duplicate jobs |
| Load | Compare sustained throughput, tail latency, error rate, memory and GPU use against agreed budgets |
| Mutation | Kill changed Python and Java mutants through each repository's mutation target |

## Open questions

Which environment will run the comparison, who provisions the service certificates,
and what measured regression limits will determine adoption?
