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
- [x] Match the Java prediction settings with history disabled in both clients.
- [x] Measure the generated Java HTTP client in repeated isolated runs and record
  classifier CPU, memory and device alongside latency and throughput.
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

A passing trial requires both repositories. See the first transport slice below for verified coverage.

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

Who provisions the service certificates,
and what measured regression limits will determine adoption?

## HTTP baseline

Use the [matched Java runs](http-baseline.md) for transport comparisons. The earlier
Python run below included history writes, which HealthScanAI disables.

### Initial Python measurements

Use isolated local containers and synthetic images for the trial. At classifier
`27d7e944`, a Python HTTPX client sent a Keycloak service token over HTTPS through
nginx. Each route used a fresh client, one warmup and 100 measured calls with
four workers. Latencies cover the request through body receipt. Percentiles use
nearest rank. All 300 calls returned 200.

| Route | p50 ms | p95 ms | p99 ms | Requests/s |
|---|---:|---:|---:|---:|
| GET /health | 3.66 | 5.30 | 7.70 | 1029.61 |
| GET /api/v1/models | 6.21 | 9.65 | 13.23 | 615.17 |
| POST /api/v1/predict | 260.68 | 313.04 | 352.40 | 15.03 |

Predictions cycled through eight 224×224 RGB JPEGs from the integration suite's
`_make_test_jpeg` with seeds 42 through 49. Confidence was in range and probabilities
summed to one within 0.001. These preliminary numbers cover three of the 19 operations.

## First transport slice

- [x] Pin the compiler, lint and compatibility tools. Generate Python and Java clients
  for detailed health, prediction without history and the download event stream.
- [x] Start a separate opt-in mTLS listener inside the API lifespan. Require a
  service bearer token and deadline. Reuse the loaded models and download event hub.
- [x] Test with a generated client on loopback, including missing identity, corrupt
  images, concurrent calls, terminal events, cancellation and shutdown.
- [x] Build Python bindings from the packaged schema and compare the wheel with fresh output.
- [x] Verify generated files, the existing HTTP contract and the full test suite.

The listener stays off until explicitly configured. A partial trial cannot switch
HealthScanAI over. Keep that change pending until all 19 operations are supported.

The first slice implements 3 of 19 operations. [Paired measurements](paired-trial.md)
cover 1,600 successful Java requests across four stacks. The generated Python
client checked parity with HTTP on the real container. Local unit tests verified
the stream snapshot, terminal event and cancellation cleanup. Both generated
clients verified NOT_FOUND on the wire. A live successful download through
HealthScanAI is still pending. HealthScanAI itself remains on HTTP and SSE.

The Python wheel compiles `proto/classifier/v1` during the build. Commit the schema
and the generated Java sources in `sdk/java`. The Linux amd64 generation toolchain pins the Python compiler
and Buf in the uv lock and verifies Maven Central executables by SHA-256.
The classifier reuses the gRPC runtime and Protobuf versions already locked for
TensorFlow. A deliberate temporary deletion of Predict failed the Buf compatibility
check. The new listener shares the API lifespan, Keycloak policy, model manager,
upload limit, event queue and OpenTelemetry providers.

## Job reads and training events

- [x] Add GetDownloadStatus, GetTrainingStatus and WatchTraining using shared snapshots.
- [x] Check missing jobs, absent metrics, terminal states, cancellation and bounded queues.
- [x] Verify generated clients, authenticated container calls, outage recovery and load.
- [x] Run the full suite and mutation gate before review.

## Paginated reads

- [x] Share HTTP ordering, limits and opaque cursors for models, datasets and jobs.
- [x] Preserve optional values, full totals and dataset paths on every page.
- [x] Check authenticated parity, bad cursors, bounded capacity, load and issuer outage.
- [x] Verify both generated clients, mutation coverage and the full suite.

## Model management

- [x] Share discovery, confined loading, activation and unloading with HTTP.
- [x] Require creator credentials for all three writes before model access.
- [x] Validate metadata before replacing a registry entry.
- [x] Preserve legacy cursors and use compact UTF-8 hex when JSON exceeds 512 characters.
      Both transports reject custom aliases over 255 UTF-8 bytes before loading so every
      accepted alias fits a compact cursor (HTTP 422 or gRPC INVALID_ARGUMENT).
- [x] Verify mTLS state changes across transports, denial and cleanup.
- [x] Run contract, unit, integration, stress, chaos, load and mutation checks.
- [x] Sign invalid-claim test tokens at execution so expiry cannot mask issuer failures.
- [x] Isolate first-wave latency observed on health and dataset reads in CI.
      All 36 stack cases passed locally with a 22.5 ms maximum for health.
      Run 50540203001 showed only requests 0–19 stalled. Require channel readiness
      within two seconds before 400 calls on 20 clients with the same strict p95 limit.

## CI container startup and read latency

- [x] Verify the Docker job passes the smoke-tested image to all image fixtures.
- [x] Run the image suite against a single prebuilt tag, including the 20-client tests.
- [ ] Identify the shared pause across health, jobs and dataset reads without changing budgets.

The trial checkout timed out after 720 seconds while Compose built the API.
Use the image already loaded and smoke-tested by the Docker job, as make
check does. Each fixture still creates isolated containers. The workflow
test rejected a missing or wrong fixture tag, mismatched build tag and
disabled image loading. All 70 workflow and pin checks passed.

On 6b457f57 with this change all 80 image tests passed locally. Wall time
per 400-call batch was 0.293 s for health, 0.322 s for models, 0.345 s for
datasets, 0.311 s for jobs and 0.512 s for discovery. Client GC pauses
stayed below 1 ms. No request or readiness budget changed.

Hosted runs 51163525420 (health), 51162390441 (jobs) and 51253096716
(datasets) each had 20 slow requests after channel readiness. The local
run did not reproduce the pause. Verify the Docker job on a hosted runner
before attributing the latency to image builds. The Pillow 13.0.0 audit
still blocks make check.

Local integration of #189 at edd4051d with main 6128425b passed actionlint,
47 workflow and image isolation tests and three Renovate tests. Hosted job
158966297383 passed 80 image tests before the CPU change. The combined
image build was stopped for shutdown before the CPU tests. Run both
apps/api/tests/integration/test_onednn_off_image.py cases on resume.
The full check stopped at Pillow 13.0.0 (CVE-2026-137940).
