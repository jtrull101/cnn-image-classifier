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
- [x] Agree on parity fixtures and numeric latency, throughput, resource and error budgets
  from a repeatable HTTP baseline. Use synthetic images and isolated workspaces.
- [x] Define versioned `classifier.v1` Protobuf services with explicit request, response
  and error contracts. Pin Buf, protoc and plugins. Generate Python and Java bindings.
  Run lint, breaking checks against the base branch and generated diff checks in CI.
  Reserve removed names and numbers. Add Make targets for generation and verification.
- [x] Implement the Python server using the same model, job and dataset state and
  authorization logic as FastAPI. Avoid a second model allocation or HTTP proxy.
  Prove detailed health, single prediction and one server stream first.
- [x] Cover remaining operations, cursor semantics, upload limits, idempotent job
  starts, cancellation and typed gRPC failures. Preserve error privacy. Bound message
  sizes and reject images above the configured upload ceiling.
- [ ] Stream image chunks if a supported payload exceeds the unary limit.
  The current listener reserves space for the envelope above the upload ceiling.
  No chunked upload RPC has been implemented.
- [x] Require mTLS and validate Keycloak service tokens in metadata. Preserve user
  and creator privileges. Set deadlines on every call, propagate trace context and
  record latency, status and active streams without logging credentials or images.
- [x] In HealthScanAI replace generated HTTP calls and the SSE relay with generated
  Java stubs behind a single transport setting. Keep its browser WebSocket relay.
  Handle backpressure, disconnects and terminal events without polling.
- [x] Exercise all 19 operations with only the classifier gRPC listener reachable.
  Assert zero REST, SSE and WebSocket attempts from the backend to the classifier.
  Include service health checks and audit new call sites. No automatic HTTP fallback.
- [x] Compare the two runs, document results and rehearse explicit rollback by
  switching the whole client back before accepting new work. Never dual-submit jobs.
- [x] Record the adoption decision and any remaining gaps.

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
clients verified NOT_FOUND on the wire. This first slice used HTTP and SSE in HealthScanAI. The later [public archive trial](#public-archive-trial) covers both transports.

The Python wheel compiles `proto/classifier/v1` during the build. The Java sources JAR builds
from the packaged schema. The Linux amd64 generation toolchain pins the Python compiler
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
- [x] Follow dataset cursors in HealthScanAI when resolving names for inspection or training.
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

## Prediction comparison

- [x] Add ComparePredictions using the shared model selection and partial failure rules.
- [x] Verify generated bindings, signed user calls and HTTP parity with synthetic images.
- [x] Check malformed inputs, oversized messages, issuer outage, concurrent load and mutations.

HealthScanAI 4772fd0 passes a file and a list of model names. An empty selection
uses the registry snapshot. Preserve the filename and each model's result, including
ERROR for failed models. Never save comparison history. Keep selection metadata
within the existing RPC envelope to bound work on small images.

The local container suite compared all loaded models and an explicit selection
with one missing model. It checked recovery across a Keycloak pause and 100
comparisons on four clients with every prediction successful and p95 under two
seconds. The shared helper and transport had 255 killed mutants.

Remaining classifier calls from HealthScanAI 4772fd0 after comparison, in implementation order.

- [x] Inspect a dataset with the same path confinement and creator check as HTTP.
- [x] Delete a dataset with creator authorization and path checks.
- [x] Start a URL download with the existing safety and idempotency checks.
- [x] Start training and replay duplicate requests without creating a second job.
- [x] Cancel training and observe the terminal state on the existing stream.

## Dataset inspection and deletion

- [x] Share creator-only dataset detection and deletion with HTTP.
- [x] Restrict deletion to one directly named directory. Reject nested paths and symlink aliases.
- [x] Test signed role denial, confinement and optional sample dimensions in isolation.
- [x] Compare real HTTP and RPC results for synthetic classes in a private volume.
- [x] Verify concurrent inspection, invalid input, issuer outage and mutation coverage.

## Job submission

- [x] Authorize creator calls before validation, replay or background work.
- [x] Reuse the HTTP job handlers, key store, URL checks and stream notifications.
- [x] Drain submitted tasks with the server and release reservations on submission failure.
- [x] Exercise duplicate starts, conflicts, limits, denied destinations and role checks.
- [x] Verify HTTP and RPC visibility, concurrent retries, issuer outage and mutations.

Use the same HTTP method and route for the key slot. Fingerprint the compact
JSON form of supplied fields. A different body with the same key must fail
without starting another job, including after a transport switch.

Download tests verified both replay directions, 400 concurrent requests for one
key, creator denial, issuer recovery and the terminal event for a blocked
loopback destination. The combined run passed after the earlier GPU allocation
and Docker socket failures.

- [x] Verify the combined job changes with the full suite.

## Training submission and cancellation

- [x] Share all HTTP defaults, validate filenames before queuing and enforce creator access.
- [x] Verify typed submission, idempotency, invalid options and job lookup errors.
- [x] Exercise the real terminal stream, issuer faults and concurrent replays.
- [x] Check package generation, full tests and mutation results.

Cancellation follows HTTP semantics. It publishes a final snapshot and removes
the job from the registry. A training thread already executing may still run.

The generated service exposes 19 methods. A synthetic one-epoch training run
completed over mTLS, replay returned the same ID, and a live subscriber received
cancellation before EOF. The full local suite passed 2,253 tests with 96.92%
coverage using `TF_GPU_ALLOCATOR=cuda_malloc_async make check`. All 116 job
submission mutants were killed. The explicit project-name checks replaced the equivalent
hexadecimal regex mutation. See the boundary checks below.
HealthScanAI rollout remains open.

## Concurrent training and issuer recovery

Twenty callers shared one idempotency key across HTTP and gRPC. The test
uses matching compact JSON bytes because the existing store fingerprints
request bytes. Exactly one original receipt was issued. A competing request
can report in-progress while the reservation is open. Once accepted, both
transports replayed the original job ID and timestamp. Changing the project
under the same key returned ALREADY_EXISTS. One additional job was listed
and its completed snapshot matched the training stream.

In a separate run the classifier accepted an existing creator token during
a Keycloak pause and denied a forged token access to the stored receipt.
After recovery a fresh token replayed that job. The shared scenario builder
unwinds faults in reverse order and has nine tests covering failed injection,
validation, cleanup and incomplete configurations. The full classifier check
passed 2,264 tests at 96.82% coverage on 2026-12-20.

## HealthScanAI integration trial, 2026-12-20

Classifier `3dd83161` ran against the local HealthScanAI worktree on
`00603d1` with uncommitted transport changes. This evidence applies to
that worktree. It does not establish deployment or support on either main
branch. Keep HTTP as the default until the remaining gates pass.

Run these targets from the HealthScanAI trial worktree with
`CLASSIFIER_REPO` pointing to a classifier clone containing the pinned
revision. Each target builds the image from a Git archive of that revision.

| Target | Verified locally |
|---|---|
| `make cnn-grpc-parity` | Same 17 controller operations and two authenticated WebSocket streams on each transport. No connection to the inactive classifier address. Both application probes returned UP. Inspection and training found the dataset after 200 earlier entries on both transports. |
| `make cnn-grpc-parity` rolling switch | 100 predictions on gRPC, 100 across both clients and 100 after closing gRPC. All matched and HTTP retained the active model. |
| `make cnn-grpc-load` | 920 sustained requests without errors, 64 successful burst predictions and 16 terminal download failures delivered. |
| `make cnn-grpc-chaos` | Dropped classifier connection, stalled TLS, exhausted stream capacity, unavailable issuer and a disconnected training watch. The second inventory call failed during a disconnect and a fresh lookup succeeded after recovery. Both training watches used the same absolute deadline. Completion reached the client with one job in the registry. |
| `make check` | 839 regression and six HTTP load cases passed, including five ArchUnit rules guarding client access and configuration. |

Both transports delivered CANCELLED after RUNNING and returned 404 after
removal. An active worker can continue after tracking ends. Downloads covered
a rejected loopback URL. The [public archive trial](#public-archive-trial) also verified success.

The matched CPU benchmark used three fresh HTTPS/gRPC pairs and 1,800 timed
calls. Median per-run p95 in milliseconds was 16.68 versus 9.63 for health,
22.34 versus 6.27 for model lists and 171.99 versus 159.92 for predictions.
Prediction p99 rose from 173.15 to 185.21 ms. The fixed HTTPS-first order
and three routes limit generalization. See HealthScanAI's
`plans/classifier-grpc/benchmark.md` for individual runs. These direct TLS
measurements use a different setup from the earlier nginx baseline.

Before adoption, resolve four Java model mutations across both transports,
three HTTP dataset mutations, one HTTP cancellation mutation and three relay mutations.
Agree on resource and performance
limits and certificate provisioning. Keep generated
bindings at package build time and preserve every validation gate.


## Configured upload limits

Compose omitted `IMG_CLASSIFIER_MAX_UPLOAD_BYTES`, leaving both transports
on the default even when the operator set a smaller limit. A stack configured
for 5 MiB accepted an extra byte. After forwarding the setting, HTTP prediction,
gRPC prediction and gRPC comparison accepted the same 5 MiB synthetic JPEG
and returned matching scores. One extra byte returned HTTP 413 and gRPC
RESOURCE_EXHAUSTED. Health remained available. The configured file ceiling
fits inside the unary receive limit with 4,096 bytes reserved for framing.

## Download stream telemetry

- [x] Check the active count, parent trace and duration with in-memory OpenTelemetry providers.
- [x] Verify successful and failed job snapshots finish normally and cancellation releases the stream.

This unit test covers positive and negative lifecycle paths. Existing transport
integration, stress, chaos and load scenarios remain unchanged. No runtime code changes.

The three cases passed with real in-memory providers. A failed download is a
delivered terminal snapshot with RPC status OK. Cancelling a blocked read records
CANCELLED. Each stream returns the active count to zero and records one duration.
The first full run timed out removing the OpenBao container after all tests
passed. The unchanged rerun passed all 2,267 tests with 96.82% coverage.

## Package outputs

- [x] Build the Java sources JAR and Python distribution without writing generated sources to the checkout.
- [x] Compare packaged sources to fresh output from the pinned generators and check repeatability.
- [x] Retire the committed Java snapshot and keep the package comparison in CI.

Use a clean archive for the build test. Verify missing or mismatched generated
files fail validation. Packaging has no live service, concurrency or load path.

The clean archive build initially created `sdk/java`. Two new builds produced
byte-identical sources JARs without a source tree write. The JAR matched all
88 Java files generated by HealthScanAI at `d6c1072`. Removing either Java
generator from the archive build failed validation. The tracked-file guard
caught all 88 files before removal. CI checks the unmodified Java sources
and the Python wheel against independent compilation from the checkout.

The guard also rejected each generated Python module, type stub and Java
fixture staged separately in a temporary index. ShellCheck, Buf checks and
both package targets passed. The full suite passed 2,267 tests at 96.82%
coverage. Runtime stress, chaos and load are unchanged by this build-only step.

## Rejected training names

- [x] Pin the control-character boundary and forbidden separators in the shared request schema.
- [x] Reject unsafe prefixes on both authenticated transports before racing a corrected submission with the same key.

The existing concurrent replay check must still observe one job and one original
receipt. The validation checks exercise bad names without changing the load budget.

The replacement matched the previous validator for every Unicode code point
and the empty string. All 12 validator mutants were killed. The complete
dataset path, gRPC job and transport modules killed 53, 116 and 239 mutants
respectively without timeouts. See the [worker results](../mutation-testing/plan.md)
for timeouts elsewhere.

The standalone Compose setup timed out building its image. With the standard
prebuilt image, `make check` passed 2,275 tests at 96.79% coverage, including
issuer faults, request load and concurrent replay. A name containing a control character
returned INVALID_ARGUMENT and a colon returned HTTP 422. Neither response
echoed the submitted name. The corrected request reused the key across both
transports and produced one completed job.

## HealthScanAI connection and rollback

- [x] Map the Spring properties to the server trust requirements.
- [x] Document how to verify the selected transport and switch back before accepting work.

HealthScanAI `6eb9cda` uses a single startup selector. The parity fixture
uses local addresses and temporary certificates. The Compose example requires
shared DNS and separately issued identities. Issuance, renewal ownership and
an adoption decision remain open. The restart test recovered on the original
channel after container replacement. Changing the certificate files still
requires restarting the process that loaded them.

## HTTP comparison upload parity

- [x] Reproduce an oversized comparison returning per-model errors with HTTP 200.
- [x] Reject the whole upload before comparison and retain real per-model failures.
- [x] Check the exact limit, overflow, privacy and recovery in both applications.

Use the existing unit, mutation and Keycloak stack suites. Repeat the browser
parity and rollback trial against the corrected classifier. Existing load and
fault scenarios cover the unchanged channel and model lifecycle.

HealthScanAI rollback returned 200 for a 5 MiB image plus one byte. The
classifier unit tests reproduced this at both overflow sizes. Reading once
before model selection restored 413 and bounded reads to the limit plus one.
The Keycloak stack compared identical scores at the limit and rejected both
single and comparison requests above it. All 2,279 tests passed (96.83%).
All seven reader mutants were killed. The full mutation gate passed with 21
API and 14 model timeouts outside the new reader.

HealthScanAI d2e254e pins both contracts to e8e826f3. All three live suites
for parity, rollback and rolling switch passed. Both browser paths returned
422 on overflow and recovered on the same client. The six gRPC load and
15 chaos tests passed. The HealthScanAI build passed 861 regression and six
HTTP load tests with zero skips.

Direct MIME and bounded-read tests killed all 27 helper mutations in a
temporary copy with the predictions router added to the mutation scope.
The final classifier check passed 2,282 tests at 96.91% coverage.
Publish the classifier revision before the dependent HealthScanAI branch.

## Public archive trial

- [x] Pin a public ZIP and verify its contents against the original Git blob.
- [x] Match the status and terminal WebSocket event on gRPC and HTTP rollback.
- [x] Verify extraction and ZIP removal within the disposable classifier.

HealthScanAI's `make cnn-grpc-parity` requires HTTPS access to
`codeload.github.com` from the classifier container. The archive comes from
this repository's first commit, `354ebd61a1d285b104abcd77b0b8d56549bdf18f`.
It contains only a 24-byte README. The test checks its SHA-256 after
extraction because GitHub can change ZIP metadata. Synthetic image
fixtures separately cover dataset inspection and training.

All three cases passed against e8e826f3. Both transports refused a loopback
URL before successfully downloading the public ZIP in the same session.
The test uses the existing public-host and TLS checks without credentials.

## Rejected call telemetry

- [x] Inspect exported spans and metrics for deadline, authentication, permission and lookup failures.
- [x] Verify one duration, zero outstanding calls and exact public attributes on each rejection.

Unit and negative coverage use in-memory exporters. Existing successful calls
provide positive coverage. The full suite covers integration. This test-only
change adds no runtime capacity, dependency or mutation target.

All five rejection cases passed. The full classifier check passed 2,282 tests
with 96.79% coverage.

## Cross-repository verification

HealthScanAI `a58036a` pins classifier `e8e826f3` for both transports.
The five live parity cases passed with synthetic inputs, including the
19-operation trial, HTTP rollback, certificate rotation and both handoffs.
The 15 chaos cases passed. The gRPC relay bounds subscriptions and can
reconnect once on the original deadline. In the training handoff test,
a separate HTTP listener explicitly followed the original job after
gRPC shutdown. It received the terminal snapshot and the inventory
contained just that job. Automatic migration was not tested.

These results apply to local commits. HTTP remains the default pending
the adoption decision, performance budgets and the 11 open Java mutations.

## Repeated model search directories

- [x] Reproduce duplicate model paths when a configured directory repeats a default.
- [x] Scan each distinct directory once in priority order and retain same-named files in other directories.
- [x] Require matching unique HTTP and gRPC inventories in the authenticated stack.

Unit cases cover repeated roots, order and a large repeated input. Integration
uses the real classifier container. Mutation must detect a repeated scan and
loss of ordering. No external dependency or service capacity change is involved.

Both repeated-directory cases failed before the fix. With 1,024 repetitions
of two roots the original inventory included 2,046 extra entries. All seven
discovery cases passed after the fix. An injected alphabetical sort failed
all three order checks. All ten discovery mutants were killed. The full
mutation gate passed with 2,114 killed and 38 timed out outside discovery.
No loading permissions changed.

The authenticated HTTP and gRPC inventories matched with unique paths.
The full check passed 2,285 tests with 96.83% coverage.

## Comparison metadata and cutover evidence

- [x] Verify five repeated UTF-8 names count toward the wire limit before deduplication.
- [x] Reconcile the latest paired benchmark and client recovery evidence.

Unit and negative coverage exercise one byte above the envelope. The existing
exact-limit case covers acceptance. No runtime changes or new integration,
load, stress, chaos or mutation targets.

All five boundary cases passed. The duplicate-name case used 4,097 bytes
outside a one-byte image. Chunking the image would leave this metadata
unchanged. The browser comparison count limit alone cannot ensure parity.

HealthScanAI at 197f873 records four paired runs at classifier 3c274934.
All 5,600 calls across seven routes succeeded. Third-page dataset lookup
p99 fell from 409.19 ms over HTTPS to 225.85 ms over gRPC. HTTPS had lower
list p95 in three pairs. Prediction p95 changed direction between workloads.
See the dataset pagination section of `plans/classifier-grpc/benchmark.md`
in HealthScanAI. Keep HTTP as default pending agreed rollout criteria.

Both transports passed the two-client WebSocket test. After normal closure
of one client, the survivor received completion. The returning client read
the missed result by job ID and both received the next cancellation. This
does not establish durable replay or recovery from abrupt browser network loss.

## Five model names at the HealthScanAI limit

- [x] Reproduce rejection of a full selection with multibyte names.
- [x] Fit five 512-character names plus the generated filename and framing.
- [x] Preserve rejection one byte over the envelope and above the image ceiling.

Exercise unit boundaries, live positive and negative integration at capacity,
and run mutation testing. The listener still uses bounded unary requests.
No new dependency or fault mode. Check existing load and chaos coverage.

The 4,096-byte guard rejected both exact-limit cases before inference.
At 8,192 bytes all six cases passed. Five names of 512 three-byte characters
require 7,680 bytes plus framing. The generated filename fits in the remaining
space. The registry still limits new aliases to 255 UTF-8 bytes. A missing
name returns a per-model error, including when repeated. The image ceiling
is unchanged. The shared listener receive limit increases by 4 KiB for all RPCs.

## Client identity validity windows

- [x] Exercise expired and future client leaves signed by the trusted test issuer.
- [x] Prove fresh handshakes recover with a valid leaf and the same bearer token.

Use the shared chaos framework with the live Keycloak stack for integration,
positive controls, negative rejection and credential recovery. No application
unit, mutation, load or capacity changes. Avoid waiting for real expiry.

Both validity scenarios passed against the live classifier. The same key,
issuer and bearer token produced healthy responses before and after each
fault. Expired and future certificates produced UNAVAILABLE on fresh
channels. This covers transport identity at handshake time. It does not
test token expiry during a stream. The full check passed 2,289 tests with
96.83% coverage. Only the integration fixture and tracking changed.

## Bearer expiry during job streams

- [x] Open both watches with a real Keycloak token and advance the JWT verifier clock.
- [x] Verify expired reconnects fail, open calls finish and new credentials recover.

Exercise the shared chaos framework on an isolated mTLS listener with
real job stores. Integration covers positive delivery, negative reconnects
and recovery. This characterizes authentication at admission. No production
unit, capacity, load or mutation target changes.

At 135e63d8 the live Keycloak and mTLS test advanced only the JWT
validation clock by one hour. Both new RPCs rejected the original token
before sending data. Already admitted watches delivered cancellation and
download completion, then EOF. After restoring the clock, a distinct
service token read each terminal snapshot once on the same channel.
The full check passed 2,290 tests at 96.83% coverage. This test uses
the Python client and leaves the production authentication policy intact.

## Manual CI verification

- [x] Check both full-suite workflows install the pinned Gitleaks binary
  before running the clean and rejected commit integration cases.

Run 50874309738 failed both real hook tests without Gitleaks. The workflow
test failed for manual CI and passed for PR checks before the fix. Local
make check then passed 2,292 tests at 96.95% coverage. Stress, load, chaos
and application mutation do not apply to the workflow step ordering change.

- [x] Verify the corrected manual workflow on GitHub.

## Dataset inventory cost

- [x] Verify page reads only enumerate selected datasets, preserving ordering,
  total, cursor and item counts. Check invalid cursors before item enumeration.
- [x] Run paging unit tests, full integration checks and mutation testing.
  Repeat the paired load trial after updating the classifier pin. Existing
  stress and outage cases exercise the unchanged transport boundaries.

Both scan-count regressions failed before the change. The middle page
now opens two of five datasets and an invalid cursor opens none.
All 158 focused tests passed. Targeted mutmut killed all 33 inventory
mutants after adding a missing-root case. Full make check stopped on
Docker socket timeouts and a Ryuk name conflict (68 passed, 3 failed,
6 errors). Full mutation, live integration, load, stress and recovery
verification remain open. Keep the HealthScanAI pin unchanged pending
isolated checks. No latency improvement is claimed from scan counts alone.

### Verification at 0980377a

The unchanged full check passed 2,295 tests with 96.90% coverage.
The mutation gate detected all 1,890 API and 295 model mutants,
including 24 and 14 timeouts respectively. All 33 new inventory
mutants were killed. The HealthScanAI 293acfd local trial passed
five parity, six load including overload, and sixteen chaos cases.

Keep HTTP as default. The agreed gates require zero errors, no p95 or
throughput regression per paired operation, and CPU and peak memory
each at most 110% of HTTP. All 5,600 calls passed absolute limits.
Dataset lookup improved in every pair. Prediction and comparison missed
both relative gates in pair two. Dataset listing missed p95 in pair three.
The trial used a temporary pin and restored b92112f9 afterwards.

## Timing differences at 0980377a

- [x] Compare all 56 operation timings in each of the two local runs.
- [x] Measure per-operation CPU time and host contention alongside each transport.
- [x] Decide how both transports should handle oversized comparison names.

The table pairs the same operation and execution order in the two runs.
Each cell gives HTTP / gRPC. Each transport timed 100 calls per row.

| Pair and operation | Run | Median ms | p95 ms | Calls/s |
|---|---|---|---|---|
| 2 prediction | First | 102.80 / 136.41 | 135.98 / 161.73 | 34.85 / 29.38 |
| 2 prediction | Second | 98.02 / 90.19 | 134.40 / 116.31 | 36.07 / 42.74 |
| 2 comparison | First | 196.70 / 258.97 | 260.11 / 320.87 | 19.82 / 15.22 |
| 2 comparison | Second | 187.34 / 174.23 | 227.31 / 204.36 | 20.70 / 22.53 |
| 3 dataset list | First | 28.40 / 29.27 | 37.39 / 40.26 | 137.00 / 139.54 |
| 3 dataset list | Second | 29.55 / 28.33 | 43.19 / 40.98 | 130.70 / 135.12 |

In pair two, gRPC ran first both times. Its median prediction and comparison
latencies fell by about a third between runs. Both operations improved across
the distribution. In pair three, gRPC dataset p95 actually rose by 0.72 ms.
It passed the second time because HTTP p95 rose by 5.80 ms. Throughput passed
both times. Aggregate container CPU and peak memory cannot explain individual
operations. Keep HTTP as default and retain all four paired gates.

The browser constrains comparison count to five. Its controller does not
apply the 512 UTF-16 unit load-model limit to each comparison name. An
oversized list of unknown names can exceed the 8,192-byte framing allowance
even with a one-byte image. Streaming image bytes alone cannot fix this.

## Directory metadata during lookup

- [x] Profile a third-page lookup across 201 directories at 7a520f52.
- [x] Avoid repeated path metadata queries while preserving names, paths and counts.
- [x] Verify paging boundaries and mutation coverage.
- [ ] Resolve the Pillow audit, pass make check and meet the paired load gates.

Unit and negative cases cover metadata reads, non-directories, absent roots
and invalid cursors. Exercise real directories and both transports under
concurrent load, at page boundaries and during dependency failures.
The baseline made 606 stat calls and took 3.61 ms per lookup at the median
of seven runs of 30 lookups on an isolated local filesystem.

The first-page and full-page cases each reproduced six redundant path
checks before the change. All 28 paging tests passed after the change.
Median lookup time fell to 2.30 ms locally. All 36 inventory mutants
were killed. The full gate detected 2,188 mutants including 38 timeouts
elsewhere. Lint and type checks passed.

On 2026-12-21 pip-audit stopped make check at Pillow 13.0.0.
[PyPI metadata](https://pypi.org/pypi/pillow/13.0.0/json) listed
CVE-2026-137940 with no fixed version. Both main at 6b457f57 and this
branch pin that release. Await a remediation decision before proceeding.
The local timing does not establish cross-service performance.

## HealthScanAI profiling results

HealthScanAI commit 9d54b9a records both local profiles in
`plans/classifier-grpc/benchmark.md`. Each profile measured seven operations
per transport over four pairs. Dataset listing met both timing gates in
one pair at b92112f9 and all four at 0980377a. At 0980377a dataset lookup
still missed p95 in pair one and comparison missed p95 and throughput in
pair four. These runs predate the uncommitted directory metadata change.
Keep HTTP as default.

## Verified branch and comparison contract

[Manual CI run 51071539805](https://github.com/jtrull101/cnn-image-classifier/actions/runs/51071539805)
at 5a6d6842 passed 2,289 pytest cases including the directory metadata
change. This job does not run the dependency audit in make check.

HealthScanAI 3581ec3 caps each of five comparison names at 512 UTF-16
units before transport selection. The authenticated MVC test at aae8142
confirmed 400 for an oversized fifth name. The allowed names occupy at
most 7,680 UTF-8 bytes in total, within the previously tested envelope.
The control applies to both transports. The dedicated paired live run
remains pending the Pillow fix. HealthScanAI 93ee07b resolved the
11 outstanding Java mutation cases.

## Single-image inference

HealthScanAI 30ea6c5 records all 19 live operations and rollback at 3e713442.
Pairs one and three missed timing gates on prediction and comparison.
The owner approved isolated synthetic tests while release remains blocked.

- [x] Profile CPU time and host pressure across four pairs at 3e713442.
- [x] Measure the Keras batch entry points with identical synthetic inputs.
- [x] Verify normalized batch shape, scores, history and errors before adopting a change.
- [x] Repeat live parity, stress, chaos, load and paired gates on any candidate.

The 3e713442 profile on HealthScanAI 30ea6c5 failed prediction p95 in
pair two and comparison p95 and throughput in pair four. All other gates
passed. Each 100-request gRPC batch consumed about 11 to 12 CPU seconds
for prediction and 22 to 24 for comparison.

The API already has a normalized single-image batch. Use Keras
`predict_on_batch` in the existing worker thread to avoid setting up a
dataset iterator for each call. Both transports share the implementation.

With four workers, eight seeded 16 by 16 RGB inputs and 100 calls per
batch, both implementations returned identical float32 scores. CPU p95
was 88.94 and 125.49 ms for predict versus 2.93 and 3.44 ms for the batch
method. GPU p95 was 104.26 and 91.66 versus 2.33 and 3.61 ms. This measures
a small pooling and dense model, not end-to-end transport performance.

Three direct dispatch tests failed before the change. All 161 focused
tests and two real Keras concurrent score tests passed after the change.

At ec19ba0a all five mutmut 3.10.0 mutations intersecting the changed
dispatch line were killed (73 through 77). The focused run used an isolated
archive with the predictions router and its unit tests added to the default
selection. This router is outside the regular CI mutation selection.

HealthScanAI passed five live parity cases (19 gRPC methods, HTTP rollback,
transport switching and certificate rotation), 16 chaos and six load cases.
The initial benchmark failed on HTTPS handshakes during comparison. After
the fixture reused the client's TLS socket factory, 5,600 calls completed
with matching outputs. All four pairs met inference p95 and aggregate
resource gates. Health and discovery missed timing in three pairs, prediction
throughput in one and dataset throughput in one. Do not switch the default.
Classifier make check stopped on Pillow 13.0.0 CVE-2026-137940.

## Model discovery

- [x] Verify one scan per distinct root with mixed formats, missing paths and 1,024 repeats.
- [x] Check mutations and measure discovery with synthetic directories.
- [x] Repeat live parity, fault injection and load against aec1dd68.
- [ ] Repeat paired timings before rollout.

Against 56e12213, median microseconds per call over five repeats dropped
from 37.8 to 12.8 (one file), 106.0 to 51.3 (30) and 1890.2 to 1214.3
(1,000). Each run searched a temporary root with alternating Keras, H5
and text files, a missing path and the same root again. Results matched.
All 33 manager tests passed and all 20 model_paths mutants were killed.
Formatting, lint and types passed. The Pillow audit still blocks make check.
These local measurements do not establish transport performance.

## Shared comparison decode

- [x] Reproduce repeated decoding across models and verify independent requests.
- [x] Decode only after validation, reuse pixels within one comparison and keep model-specific resizing.
- [x] Check mixed failures, scores, both transports, concurrency, mutation and synthetic timing.

The two and five model cases decoded each JPEG twice and five times before
the change. Both now decode once per upload, including malformed images
that return no pixels. Each model retains its own resize and inference.
All 111 focused tests passed including two concurrent Keras cases. Format,
lint and type checks passed. The full check stopped at the Pillow advisory.

In an isolated copy with the router and router tests added to the mutmut
selection, 33 gRPC comparison mutants and six changed dispatch mutants
were killed. A dispatch timeout was resolved with direct tests for wrapped
uploads. Replacing cached_property with property and removing the HTTP
wrapper independently failed both regression cases.

Eight seeded 224 by 224 JPEGs decoded identically. Median thread CPU per
comparison over five runs of 100 inputs went from 829 to 383 microseconds
for two decodes and from 2,139 to 408 for five. This measures decoding only.

- [x] Verify live parity, chaos, load and paired adoption gates on the new pin.

At 84d46fe9 the combined HealthScanAI worktree passed all five live parity
cases including 19 RPCs and rollback, 16 chaos cases and six load cases.
All 5,600 measured calls succeeded. CPU and memory were within limits.
Health missed both timing gates in all four pairs, inventory missed one
pair and comparison missed one. Retain HTTP as the default. Full classifier
verification remains blocked by the Pillow audit.

## Main integration at 6128425b

- [x] Use one authenticated call to connect all four load workloads, retaining measured calls and budgets.
- [x] Verify the polling regression, all four workloads and the production CPU image.
- [ ] Recheck the paired HealthScanAI trial with the updated image before rollout.

The main branch regression detected three more connectivity pollers in the
trial. All four workloads now call authenticated GetHealth before measuring
requests. The warm-up uses the original two-second trial connection bound.
The measured operations, request counts and latency assertions are unchanged.

A cold Compose build timed out at 720 seconds during image export. Building
once with make test-image and using CLASSIFIER_CHECK_IMAGE passed all 288
focused tests including both production image cases and eight stack cases.
Ruff and Pyright passed. The full make check still stops at the Pillow audit.
The ten full runs and cross-service verification remain outstanding.

## Eight-worker verification at 9d79bd11

The first invocation passed a custom TEST_IMAGE into nested Make calls,
changing the default tag under test. Eight TensorFlow processes also
exhausted the 6 GiB GPU alongside the real container. Run the pytest
command from make test-parallel with the prebuilt CLASSIFIER_CHECK_IMAGE,
without a Make variable override. Set CUDA_VISIBLE_DEVICES to an empty
value for host workers. The Compose detector still selected the GPU,
and the container training and prediction assertion passed in every run.

| Run | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Passed | 2571 | 2571 | 2571 | 2571 | 2571 | 2571 | 2571 | 2571 | 2571 | 2571 |
| Seconds | 283.70 | 363.56 | 295.54 | 258.43 | 250.73 | 235.01 | 252.71 | 233.37 | 236.37 | 227.19 |

No skips. The separate browser suite failed in run three after two clean
runs. See the pin-dependencies plan on fix/local-ui-scripts. The client
at 9eb4f4e passed 27 live cases on this classifier revision. All four
timing pairs missed adoption. Keep HTTP as default.

### Classifier font cache at startup

- [x] Reproduce font discovery on a fresh image and a read-only root with private tmpfs.
- [x] Build the index with the runtime's own Matplotlib and fonts. Verify a cache
  hit and a rendered plot on both filesystems without changing readiness deadlines.
- [x] Verify override handling, concurrent startup and real transport behavior.
- [ ] Pass make check after a patched Pillow release.

Both probes missed the cache in image 94f4564cde82. Copying the directory
also copied its 0755 mode onto temporary storage. Copying just the index
preserved 0700. Image f3f34d8e6dd5 reused the cache and rendered a PNG on
both writable and read-only roots. The CPU prediction guard passed.
All 58 policy and unit cases passed, and mutmut killed 35 of 35 mutations
in the startup helper. Ruff and Pyright passed. The full check stopped at
Pillow 13.0.0 (CVE-2026-137940). The first intermediate writable image probe
timed out. A cache hit does not prove that every cold start meets readiness.

At c598e1a7, the pinned image 65dcb944cdd0 passed four policy and three
image cases. Two simultaneous workers on one read-only root with shared
tmpfs loaded distinct private indexes and removed them on exit. A third
worker kept its custom directory and marker. HealthScanAI recorded five
parity, 16 chaos and six load passes against this revision. The full
classifier check stopped at the same Pillow advisory before the suite ran.

### Dependency compilation during startup

- [x] Measure read-only imports. A Python audit hook counted 4,524 compile
  events under site-packages in the pinned image.
- [x] Verify TensorFlow and Keras use prebuilt bytecode as the runtime UID.
- [x] Compare import times and concurrent transport readiness.

On both writable and read-only roots the API compiled 2,087 distinct
TensorFlow and Keras paths before the build change and zero afterwards.
The compile step took 5.7 seconds. A cold dependency install exhausted the
fixture timeout. With make test-image first, both image cases and three font
cache cases passed under the root pytest configuration. The dependency
audit still stopped make check at Pillow 13.0.0 (CVE-2026-137940).

#### Matched startup comparison at fa014a82

Six pairs ran concurrently within each pair, alternating launch order.
The control image `c987b5a54d8e` omitted the compileall step. The comparison
image `4b1e4835f101` inherited all 16 control layers and added just the
Dockerfile's TensorFlow and Keras compilation layer. The separately built
historical images differed in other layers and were excluded from this table.

Each fresh container ran as UID 10001 with a read-only root, temporary
storage in memory and only loopback networking. A temporary Python probe
started its monotonic clock immediately before importing img_classifier_api.app.
After Uvicorn startup it concurrently checked HTTP health for a healthy 200
and a mutually authenticated GetHealth call without a bearer token for
UNAUTHENTICATED. Both checks and graceful shutdown passed in all 12 launches.

| Pair | Control import (s) | Compiled import (s) | Control both probes (s) | Compiled both probes (s) |
| --- | ---: | ---: | ---: | ---: |
| 1 | 15.01 | 11.24 | 15.47 | 11.70 |
| 2 | 11.93 | 8.94 | 12.33 | 9.35 |
| 3 | 11.51 | 8.56 | 11.92 | 8.99 |
| 4 | 11.79 | 8.78 | 12.21 | 9.17 |
| 5 | 10.89 | 8.26 | 11.26 | 8.65 |
| 6 | 11.19 | 8.18 | 11.58 | 8.56 |
| Median | 11.65 | 8.67 | 12.07 | 9.08 |

The median time to both responses fell by 2.98 seconds. This measures
process startup with shared host caches. It excludes container creation,
certificate generation, token acquisition and authenticated inference.
The separate HealthScanAI trial on 369ae30 missed health p95 and throughput
in four pairs against fa014a82. Keep HTTP as default.

### Authentication scheduling on image 190cbe76856c

- [x] Measure key selection, verification and scheduling for authenticated health.
- [x] Compare the default executor with one dedicated authentication worker.
- [x] Hold a signing-key refresh open and check recovery with a known key.
- [ ] Verify a candidate with the real Java client, both streams and the paired adoption gates.

Temporary probes used a read-only container with loopback only, an ephemeral
HTTPS signing-key endpoint, synthetic signed tokens and a separate Python
client process over mTLS. No production setting changed. Of 400 measured
calls at concurrency four, p95 in milliseconds was 0.024 for configuration,
0.105 for key selection, 0.594 for verification, 0.356 from entry to worker
start and 0.532 from worker return to coroutine resumption. Total authentication
p95 was 1.298 ms. These percentiles are independent.

After a worker-count screen, 24 batches of 1,024 measured GetHealth calls
completed with healthy responses. Each batch had one warmup. The rows show
medians of four batches, alternating default, one, one, default at each
concurrency in ascending and descending order.

| Callers | Workers | Client p95 ms | Calls/s | Authentication p95 ms |
| ---: | --- | ---: | ---: | ---: |
| 4 | Default | 3.972 | 1371 | 1.996 |
| 4 | One | 2.464 | 2077 | 1.107 |
| 16 | Default | 14.587 | 1474 | 4.503 |
| 16 | One | 9.656 | 1973 | 6.663 |
| 64 | Default | 44.421 | 1714 | 3.973 |
| 64 | One | 34.517 | 2053 | 8.471 |

A first fault probe encountered the normal 30-second unknown-key cooldown.
Advancing only the JWKS client's monotonic clock by 31 seconds per case
allowed a refresh without changing token expiry. The HTTPS handler signaled
receipt and held the response until the known-key call returned. In both
orders and with either worker setting, that call exceeded its one-second
deadline. The unknown key was refused and the next valid request succeeded
in all four cases. PyJWT holds its client lock across the refresh.

Keep the default executor. One worker improved synthetic client throughput
but raised authentication p95 at 16 and 64 callers. These measurements do
not establish Java client performance or justify relaxing key rotation,
per-call verification or any adoption gate.

### Hosted transport verification

- [x] Verify all 19 operations against classifier fa014a82 in the
  [HealthScanAI c0d164b transport job](https://github.com/jtrull101/health-scan-ai/actions/runs/52393594648/job/162064055403).
  ClassifierRpcCoverage compares inbound messages with the full service
  descriptor, including both streams. HTTP rollback expects an empty set.
  The proto files at classifier ad039b5f and HealthScanAI c4e93fb match byte for byte.
- [ ] Verify hosted mutation and account latency gates after the account repair.
  The hosted credentials constructor mutation timed out. Local c4e93fb
  killed 956/956 classifier mutations and passed all 34 load cases.
- [ ] Repeat the paired performance trial on a quiet host. Keep HTTP as default.
  The seven timed operations do not measure latency for all 19 RPCs.

### Paired profile after the account repair

HealthScanAI c4e93fb used the pinned classifier fa014a82. The contract
check passed, followed by five parity, sixteen chaos and six load cases.
The separate Linux profile completed seven operations per transport with
matching outputs. All four pairs failed the adoption assertion. CPU and
peak memory remained within the 10% limit in every pair.

| First | HTTP health p95 ms | gRPC health p95 ms | HTTP calls/s | gRPC calls/s | Other misses |
| --- | ---: | ---: | ---: | ---: | --- |
| HTTP | 3.94 | 7.46 | 1433 | 853 | None |
| gRPC | 3.88 | 7.99 | 1448 | 858 | Discovery and datasets p95 |
| gRPC | 3.03 | 21.31 | 1524 | 346 | Datasets and comparison p95 and throughput |
| HTTP | 19.09 | 7.42 | 350 | 834 | Comparison p95 and throughput |

The two slowest health batches coincided with host CPU pressure for
114 of 295 ms (gRPC) and 259 of 311 ms (HTTP). Classifier I/O wait was
zero in all eight health windows. The first two pairs missed both health
gates even with under 4 ms of host CPU pressure per window. These timings
include bearer validation on gRPC and public health on HTTP. Keep the
existing authentication and HTTP default. Quiet-host verification remains open.

### Fresh checkout image checks

- [x] Reproduce the exact image inventory mismatch on e0bd5c63.
- [x] Include test_bytecode_image.py in the expected set. Check the image
  marker and shared worker group with the existing discovery rules.

All 206 Makefile and image isolation checks passed on tracked files alone.
This is a test inventory correction. Runtime, capacity, recovery and
mutation targets are unchanged. The Pillow audit still blocks make check.

### Dashboard integration with gRPC

- [x] Combine e0bd5c63 and b0a0e8e0 on 6128425b and verify the same
  inventory and recipe corrections as 9a5c33df and 45d80086.
- [x] Retain both mutation selections, CPU-only forked mutation workers,
  the authenticated channel warmup and privacy-safe batch errors.
- [x] Pass 223 fresh-checkout checks, 2,384 unit cases, 111 browser cases,
  23 chart cases, 30 UI integrity mutations, gRPC packaging, strict docs,
  Ruff and Pyright. Regenerated dashboard assets matched byte for byte.
- [x] Exercise both transports and batch observers with Keycloak.
  The cold Compose build exceeded the existing 720-second fixture limit.
  Exporting the image alone took 826 seconds. With prebuilt image 338466d15541
  all five cases passed in 118 seconds, including 400 deliveries and a
  partial comparison failure.
- [ ] Clear the Pillow audit and verify all remaining checks before merge.
  The five live cases do not replace the full chaos or mutation suites.

### Combined suite verification on b4fba57a

- [x] Compare 63 Python, template, JavaScript and CSS files in image
  338466d15541 with the clean worktree before running the full image suite.
- [x] Pass all 112 image cases, including 55 Keycloak stack cases covering
  both transports, concurrent retries, stream expiry and issuer recovery.
  The earlier five focused cases are part of this count.
- [x] Pass 2,488 non-image, non-browser Python cases at 96.88% coverage
  and 111 browser cases. The 2,384 unit cases are included in the Python total.
- [x] Run the combined make mutation target. No survivors or uncovered
  mutants were reported. The gate counts timeouts as detected.

| Target | Killed | Timed out |
| --- | ---: | ---: |
| API | 2,004 | 21 |
| Models | 281 | 14 |
| UI integrity | 30 | 0 |
| Dashboard scripts | 177 | 1 |

The timeouts were in event delivery, downloads, HTTP idempotency middleware
and reservation lookup, model sizing and the dashboard inventory loop.
No gRPC adapter mutant timed out. The Pillow audit, hosted verification,
review and repeated concurrency checks remain open. These local checks do
not establish the HealthScanAI performance criteria.

### Package verification on branch pushes

- [x] Require branch CI to check the schema against fetched history and upload the verified bindings.
- [x] Lock the RPC build dependencies, including Hatchling transitives, and verify package hashes.
- [x] Check the built wheel, source distribution and Java sources JAR against fresh generation.

The review of 327920ae found no stream authorization defect. It did find
missing push coverage and missing Hatchling transitives. The two new
regressions failed before the fix and 273 workflow, dependency and Makefile
cases passed after it. The existing backend is now part of the locked grpc
group. Both build-rpc and grpc-check require hashes for isolated builds.
Changing only the trove-classifiers hashes caused the build to fail.
Actionlint, docs, formatting, Pyright and the package comparison passed.
Runtime stress, chaos and load do not apply to this build recipe. The
Pillow audit still prevents delivery. Recheck on hosted CI after publication.

### Comparison parity for repeated names

- [x] Reproduce duplicate HTTP inference overwriting a successful prediction.
- [x] Deduplicate in the shared comparison path after transport size checks.
- [x] Verify mixed failures, repeated names under load, live parity and mutation.

Two HTTP regressions failed at 327920ae. A repeated selection reran
inference and overwrote a successful result. The shared helper now visits
distinct names in first-selection order. Wire limits still apply before
deduplication. The HTTP tests inject one model failure and one or 100
repetitions. Both passed alongside the gRPC comparison, size and error
cases. Image b34eef2f346d passed 113 tests including duplicate and partial
comparisons, authenticated load and concurrent retries. No comparison
or gRPC transport mutant survived or timed out. This image also contains
the HTTP receipt fix described separately.

### Replay accepted HTTP jobs while background work runs

- [x] Hold the background job after the HTTP receipt and reproduce a rejected RPC retry.
- [x] Complete the reservation after the final successful send and release incomplete responses.
- [ ] Verify retries, partial sends, failed sends, concurrent replay and mutation coverage.


The HTTP-first test received 409 while a background task held the job.
The failed-send test also found an undelivered receipt in the cache.
Record a successful response after the final ASGI send returns. The store
only releases unfinished reservations. A retry inside the background task
now checks the receipt directly so a missing task fails without waiting.

The rebuilt image passed all 113 cases. The first separate Python suite
hit a Docker socket timeout while removing nginx during image export.
With the build finished, 2,633 cases passed at 96.93% coverage. This count
includes file checks over local mutation output. All 28 HTTP idempotency
cases passed. Concurrent requests and both transport orders passed on the
live stack. The full mutation gate reported 2,007 API kills and 15 timeouts,
including seven in idempotency. There were no survivors or uncovered mutants.

- [ ] Resolve equivalent status, media type and final-frame mutations after
  approval and strengthen malformed-state coverage. Leave the gate unchanged.
- [ ] Restart the review streak on the resulting head. The 327920ae reviews
  found issues in comparison, replay and build verification.

### Candidate verification on aec1dd68

- [x] Verify the local candidate with the Java client and exercise both event streams.
- [x] Check HTTP rollback, certificate rotation, dependency failures and load.
- [x] Pass all 114 classifier image integration tests on the same immutable image.
- [ ] Repeat the paired comparison on a quiet host before changing the default.

An isolated archive of HealthScanAI c4e93fb used the classifier aec1dd68
commit for both contract references and the OpenAPI file. Only the history
sync description changed in OpenAPI since fa014a82. Protobuf was unchanged.
The contract check compared both files against the candidate before building
image `sha256:218f86a5b06c7a18ad9706895e0faf40b7464ae22b5ea8f7e6c23c0ae1800bc1`.

| HealthScanAI suite | Result |
| --- | --- |
| cnn-grpc-parity | 5 passed. Observed all 19 generated operations, including both streams, and zero gRPC messages in HTTP rollback. |
| cnn-grpc-chaos | 16 passed with isolated dependency faults and recovery. |
| cnn-grpc-load | 6 passed under the existing load and burst budgets. |

The load suite checks absolute budgets. Relative p95, throughput, CPU and
memory still need the paired trial. Host I/O pressure exceeded 40% over the
minute after the run. Keep HTTP as default and the published pin at fa014a82.

### Docker job image identity

- [x] Reproduce the missing smoke-tested image handoff on a16924c5.
- [x] Pass the loaded image to the API, Keycloak and GPU fixtures without rebuilding.
- [ ] Verify the workflow and the image suite using one build.

Review of a16924c5 found a missing CLASSIFIER_CHECK_IMAGE in the workflow.
The regression failed with a missing tag. Reapplied the image handoff from
edd4051d. All 72 workflow and image isolation checks passed. The test caught
mismatched suite and build tags and a disabled local load. CI still needs a
hosted run. No latency or throughput budgets changed.

### Multi-model load fidelity

- [x] Demonstrate that an implicit selection can exercise just one model.
- [x] Compare the active model and a test-specific loaded alias on every call.
- [x] Require both predictions and retain four clients, 100 calls and the original p95 budget.

At 7c3a4396 the live test returned only one prediction when required to
produce two. A separate model instance loaded from a discovered file under a
unique name now joins the original selection. The isolated stack passed 100
comparisons with four clients, both named scores per response, probabilities
and p95 below two seconds. Teardown unloaded the alias and verified the
original inventory. No production code or performance limits changed.
The Pillow audit still blocks make check.

### Signed download URL privacy

- [x] Reproduce query and fragment exposure in names, job receipts and structured logs.
- [x] Preserve signed requests for the origin while separating local path and logging decisions.
- [x] Verify successful and failed jobs, URL edge cases and outbound log rendering.

Review on f919b42e found query credentials in default dataset names and
origin logs. Five tests reproduced the exposure. Removing the whole URL from
name derivation also revealed three host-only regressions, now covered.
The origin still receives the signature. JSON logs render HTTPX URL arguments
as paths. Failed downloads log the exception type and frames without retaining
the exception message or chain.

| Scope | Result |
| --- | --- |
| Unit, positive and negative | Success and origin failure passed through the HTTP status handler, gRPC read and gRPC stream. Host defaults, query slashes and fragments covered. |
| Integration and chaos | A local TLS origin required the signature. Redirect and certificate refusal cases passed. 248 focused cases passed overall. |
| Mutation | All 127 logging mutations killed. Reverting the filename and error handling exposed the original failures. |
| Stress and load | Full verification pending on a fresh image. |

The broader run on f919b42e ended with 2,624 passes and three nginx fixture
errors after Docker socket timeouts. The Pillow audit blocks make check.

### Cancellation before training dispatch

- [x] Reproduce a cancelled queued job reaching dataset setup.
- [x] Only launch jobs still queued on dispatch, including duplicate dispatch protection.
- [x] Verify cancellation, normal training and job event paths.

Five cases reached dataset setup after removal or in a non-queued state.
The callback now checks the record and advances the status on the same
event-loop turn before the first await. This does not interrupt TensorFlow
work that already began. All 154 training, event, privacy and RPC tests
passed. A burst of 100 callbacks scheduled the worker exactly once.
The original unguarded code failed all five negative cases. Container
verification remains pending and the Pillow audit blocks the full check.

### Concurrent signed download isolation

- [x] Reproduce shared output paths and partial cleanup across URL jobs.
- [x] Stage each transfer privately and publish without replacing earlier results.
- [ ] Protect HTTPX URL arguments before plain-text and JSON handler fan-out.
- [x] Check concurrent success, fault isolation, archive collisions and both log formats.

Two concurrent signed requests for different objects at the same path
overwrote or removed the first job's file. URL and Kaggle extraction could
also replace earlier datasets. All four cases failed before the fix.

Use a private file on the destination volume, then publish by hard link
without replacing an existing filename. A collision gets a unique prefix.
A volume without hard link support fails the job. Archive extraction
requires a new directory and leaves earlier files intact.

| Coverage | Result |
| --- | --- |
| Unit and fault handling | Concurrent successes, partial origin failure and both archive collisions passed. |
| Integration | The local TLS origin required a valid signature. Full candidate image verification remains pending. |
| Mutation | All 70 extraction mutations killed. Original shared writes failed the collision tests. |
| Stress and load | Pending on the combined image. The Pillow audit still blocks make check. |

Two real HTTPX cases exposed signed queries to plain-text handlers. The
logger now sanitizes the record before propagation. A fresh logger test
killed three registration mutations missed with preconfigured handlers.
All 286 focused tests passed. One equivalent argument-clearing mutation
remains pending approval. The full check still stops at the Pillow audit.

### HealthScanAI c4e93fb against classifier ba4b10f0

The isolated trial used matching contract references and image
`sha256:a25c1c5ee9f620c117e73364ff1328e28c445347fad5d56b56abe0f6f0ecbb8e`.
This predates download staging and the logger change.

- [x] Verify training resume over HTTP, transport switching and certificate rotation.
- [x] Run all 16 fault cases and six load cases separately. All passed.
- [x] Verify both complete transport exercises on 15b42b45. Earlier Kafka startup timed out waiting
      for RUNNING, producing six fixture failures and two skipped exercises.
- [x] Verify the later download and log changes on a fresh image.

The published pin and HTTP default remain unchanged. No timeouts or load
thresholds changed. The host remained under heavy I/O pressure.

### Redirect failures and archive publication

- [x] Reproduce signed Kaggle redirect leakage and verify both logging formats.
- [x] Check visibility and deletion while an archive is still extracting.
- [x] Keep incomplete files private and publish only the finished directory without replacement.

Review of 60990eec exposed an HTTP 403 signed redirect in the Kaggle
exception log and a partially extracted directory in the inventory. Both
download paths now log only error type and traceback frames. Archive workers
extract beside the datasets root and publish with an exclusive directory
rename. This needs a writable parent on the same filesystem. An unsupported
move fails the job without publishing a partial dataset.

| Scope | Evidence |
| --- | --- |
| Unit, positive and negative | 295 focused cases passed, including JSON and plain logs and refusal to replace existing directories. |
| Integration and chaos | Linux filesystem tests held extraction open through listing and deletion. A simulated disk failure preserved a competing replacement. Local TLS cases passed. |
| Stress | Eight contenders produced one owner. All eight lost to an existing empty directory. |
| Mutation | Restoring raw exceptions and removing the no-replace flag failed four cases. |
| Load | Real client checks on the new revision remain pending. |

Linux exercised renameat2. Windows and macOS call selection used mocks.
The Pillow audit blocks make check. No timeouts or coverage limits changed.

### Archive deployment documentation

- [x] Document same-volume writable staging, hard-link support and collision handling in docs/DATASET_SAFETY.md. The strict documentation build passed.

### Blank model aliases

- [x] Reproduce HTTP accepting an alias that gRPC cannot activate or unload.
- [x] Reject blank paths and aliases in the shared loader and preserve omitted names.
- [x] Verify both transports, registry isolation, and the contract.

HTTP accepted four unusable path or alias combinations. The gRPC listener
also returned INTERNAL for a whitespace-only derived name. Both now reject
those names before registry access. Omitted aliases still use the resolved
filename stem. The shared validation maps to HTTP 400 and INVALID_ARGUMENT.

- Unit and negative cases passed in the 174-test selection.
- All 238 gRPC service mutations were killed.
- New live alias checks require the next image. Full load, fault and stress
  checks remain pending. The Pillow audit still blocks make check.

### RPC log correlation

- [x] Reproduce a missing trace ID on a failed authenticated GetHealth call.
- [x] Prefer the active span and retain HTTP context outside a span.
- [x] Verify the updated image under concurrent client traffic.

Unit, positive and negative cases passed across 128 logging and gRPC tests.
The real SDK propagated the parent ID and restored context after the abort.
All 47 targeted formatter and trace mutations were killed. Integration,
stress, chaos and load remain unverified on this change. The full check
stopped at the Pillow 13.0.0 audit (CVE-2026-137940).

On 3b1f6c2d, both 19-operation transport tests passed against HealthScanAI
c4e93fb3. Three other cases timed out before Uvicorn readiness during
TensorFlow startup. That run did not reach chaos or load.

### Isolated verification of b9076b20

- [x] Against HealthScanAI c4e93fb3, all five parity cases (including both
  19-operation exercises), 16 chaos cases and six load cases passed.
- [x] The same image passed five Keycloak checks for blank aliases, model
  lifecycle and path confinement.
- [ ] Measure paired performance before any rollout. These suites do not
  establish the adoption thresholds or exercise the later trace change.

### Addressable model names

- [x] Reject slash-containing aliases and dot segments on both transports.
- [x] Skip unusable startup stems and retain valid fallback candidates.
- [ ] Verify unit and live positive and negative lifecycle cases, mutate
  name validation and exercise the image under stress, chaos and load.

Eleven regression cases failed before the fix. All 205 focused tests
passed afterward, including valid aliases, invalid names and fallback
selection. All eight validator mutations were killed. Formatting, lint
and Pyright passed. The Pillow audit still blocks the full check.

### Review of f20f8736 against 6128425b

1. Model addressability failed. The static discovery route shadows metadata
   for the exact name discover. Reset the streak. Six cases failed before
   reserving the route segment for aliases and stems. Case variants,
   prefixes and load remain usable.
2. Trace propagation passed inspection of the logging formatter and RPC
   scope. Added an overlapping two-parent worker test for isolation.
3. Package generation passed inspection of the Hatch hook, contract script
   and CI steps. The contract check built and verified fresh packages.

All 241 focused tests including OpenAPI passed. All eight validator
mutations were killed. The full check still stops at the Pillow audit.
Live verification of the discovery collision is pending a fresh image.

### Live routing checks

- [x] Verify f20f8736 against HealthScanAI c4e93fb3. All five parity,
  16 chaos and six load cases passed, plus eight Keycloak model checks.
- [x] Prove the old image accepts discover. The new live test received
  HTTP 200 instead of 400 on f20f8736.
- [x] Verify the repaired image rejects discover without a registry change.

### Review and verification of 3f14c552 against 6128425b

1. Routing review found a missing 400 contract. Reset the streak. Three
   failing tests confirmed that 400, 404 and 500 had no typed response
   on POST /models/load. Declare the existing problem responses and name
   restrictions. All 29 OpenAPI tests passed. The SDK matched fresh
   generation and api-breaking found no breaking change.
2. Training replay review found the shared key slot and byte equality
   consistent with ADR 19. Formatting differences remain conflicts.
3. CI review confirmed recursive push triggers and event-specific groups.
   The unchanged publish workflow still needs a separate review of how
   it selects the tested SHA for successful main pushes.

On 3f14c552 against HealthScanAI c4e93fb3 both transport exercises,
rollback and rotation passed. Training resume failed in KeycloakFixture
before the classifier call while waiting for Keycloak's listening log.
All 16 chaos and six load cases passed independently. All nine live
model checks passed, including rejection on both listeners with unchanged
registry. The later OpenAPI metadata change has only contract coverage.
Stress and full-suite repeatability remain unverified. The Pillow audit
continues to block make check.

- [x] Resolve Keycloak startup reliability and verify training resume.

### Review and verification of 5eb4b235 against 6128425b

HealthScanAI 0720655 uses in-memory storage for disposable Keycloak
containers. On a fresh classifier build all five parity cases including
training resume, 16 chaos cases and six load cases passed. The Keycloak
containers started in 18.9, 24.6 and 18.0 seconds. These checks use
temporary references and leave HTTP as the default.

1. Model contract review identified missing HTTP 404 declarations for
   metadata, activation and unload. Three tests failed before the fix.
   Reset the review streak. All 216 focused tests, SDK comparison,
   API compatibility, formatting, lint and Pyright passed after the fix.
2. Stream cleanup review found subscription before snapshot and scoped
   cleanup on disconnect in job_events.py and grpc_trial.py.
3. Packaging review verified fresh binding comparisons in grpc-contract.sh.
   CI relies on uv discovery in smoke jobs. Run 52396094090 logged Python
   3.12.16 and 3.13.18 in jobs 162072529157 and 162072528820 respectively.

The three new response declarations change contract metadata only. The
live runs predate this metadata edit. No runtime capacity or dependency
changed. Each declaration is covered by a failing-before-fix test.
The full check stopped at Pillow 13.0.0 (CVE-2026-137940).

### Failed HTTP job dispatch

- [x] Reproduce orphaned queued training, URL and Kaggle jobs when sending
  an HTTP receipt fails, with and without an idempotency key.
- [x] Publish HTTP jobs at dispatch and preserve immediate RPC visibility.
- [x] Verify retry isolation, successful dispatch and mutation sensitivity,
  then run the image, stress, chaos and load suites.

### Review of 8c94b0bd against 6128425b

1. Typed model lookup, activation and unload errors passed review. The
   three HTTP 404s use Problem and RPC writes map to NOT_FOUND.
2. Binding generation passed. The contract script compares the packaged
   wheel and sources JAR with fresh output. No stubs are tracked.
3. Replay failed. A failed HTTP send released the key but left a queued
   record for a worker that would never start. Reset the review streak.
4. Stream cleanup passed. Job events subscribe before the snapshot and
   remove bounded queues on exit.
5. Browser routes and assets matched. The chart bundle references a
   missing developer source map, pending separate asset review.

All six keyed and unkeyed HTTP failures reproduced before the change.
Starlette now registers the record in the first background task. RPCs
publish immediately after worker scheduling, before returning a receipt.
The retry cases use RPC for training and URL jobs and HTTP for Kaggle.
All 226 focused tests passed. A mutation storing None survived the first
run. Requiring the full queued record killed all 129 dispatch and RPC job
mutations. All 34 HTTP idempotency tests passed after that assertion.
Formatting, lint and type checks passed. The full check stopped on the
Pillow audit. Image verification of this revision is pending.

### Publication and cleanup outcomes

- [x] Reproduce failed status after a successful file link or archive rename.
- [x] Keep the actual publication outcome and report cleanup failures
  separately without exposing the source URL or local path.
- [ ] Check fault injection, negative publication, concurrency and mutation.

### Review of e291c167 against 6128425b

1. Dispatch ownership passed. Starlette calls background tasks after the
   final send. RPC submission schedules and registers before returning.
2. RPC error privacy passed. The existing HTTP fallback still accepts a
   zero parent span ID. A separate validation repair is pending.
3. Image isolation review found no prebuild for manual dispatch. Fixed
   in a97e55ac. Reset the review streak.
4. Publication review identified failed cleanup masking successful
   publication. Four fault cases reproduced this before the repair.

Both 8c94b0bd and e291c167 passed five parity, 16 chaos and six load
cases against HealthScanAI 0720655. Each image passed all 120 image
tests with eight workers, including concurrent training replay. These
runs predate the staging cleanup changes.

On cleanup failure, log the exception type separately and preserve
both successful publication and the original error on refusal.
All 65 dataset cases passed, including competing publishers, absent
temporary files and directory collisions. The focused mutation run in
an isolated copy expanded the router scope and killed 54 of 57 mutants.
Two rename the private extraction folder and one supplies None instead
of False to delete. Approval is pending before refactoring. No exclusions
were added. Image testing for the cleanup change remains outstanding.

### Trace context at the health endpoint

- [x] Reproduce acceptance of a zero parent span ID on uninstrumented HTTP.
- [x] Reject invalid parents while preserving valid request traces.
- [x] Check log correlation, malformed and concurrent requests, live health
  responses and mutations of the fallback parser.

Unit and image tests initially reused a trace ID with an all-zero parent.
The uninstrumented fallback now checks both identifiers. All 161 focused
logging, telemetry and RPC cases passed, including concurrent requests.
All 17 parser mutations were killed. Strict API package collection failed
on the image marker and passed after registering the existing root marker
in the package. The Pillow audit still stops make check.

### Reconnect after credential renewal

- [x] Check production cancellation against the retained-snapshot assumption.
- [x] Verify a retained terminal job replays once and a cancelled job is
  absent when the subscriber renews its credentials.
- [x] Exercise both paths over mTLS with Keycloak.

### Review of 15b42b45 against 6128425b

1. Trace handling passed. Active span IDs take precedence and the fallback
   rejects zero parents. The live probe matched each replacement to one log.
2. Cleanup test failed under forced garbage collection. Mocking cleanup
   left an armed finalizer and caused ResourceWarning. Inject the error
   during directory removal after detaching the finalizer. Four cases
   passed with explicit collection. Reset the review streak.
3. Manual CI selects the prebuilt image for both Compose stacks and the
   API marker is registered. Hosted manual execution is still pending.
4. A retained cancelled snapshot in the expiry test diverged from the real
   cancellation handler. A direct probe ended without a snapshot. The
   updated test checks cancellation delivery on the original watch,
   NOT_FOUND on reconnect and exactly one replay for completed or failed jobs.
5. Binding review confirmed 19 methods, fresh artifact checks and no
   tracked stubs. CI requires network for the checksum-verified Java tools.

With the 15b42b45 image, HealthScanAI 0720655 passed five parity cases,
16 chaos cases and six stress and load cases. All 122 image tests and
290 focused tests passed on eight workers with the updated tests.
The parser killed 17 of 17 targeted mutations. Existing cleanup mutation
decisions remain pending. The Pillow audit still blocks make check.

### Prediction problem responses

- [x] Reproduce missing typed HTTP errors on the prediction operations.
- [x] Document request-level failures, keeping per-model and per-file
  results distinct from request rejection.
- [ ] Verify the regenerated spec, client and live upload boundaries.

### Review of 11b985f1 against 6128425b

1. Watch renewal uses actual cancellation and retained terminal snapshots.
2. Cleanup fault injection detaches the temporary directory finalizer.
3. The 19 RPCs build from the packaged schema without tracked bindings.
4. The listener requires a client certificate and authenticates every RPC.
5. HTTP registration follows delivery and the RPC dispatcher registers
   accepted work before returning the receipt.
6. Branch pushes and manual dispatch each reuse a runner-local image.
7. The comparison and prediction 413 responses were missing. Reset the
   streak. Seven missing request-level errors now have typed responses.
8. A single history query exceeded SQLite's bind limit. See b259e781.
9. Dashboard aliases could address a different model. See 5ea8f3eb.

The old head passed five parity, 16 chaos and six load cases but changed
before repeatability testing. All seven new contract cases failed before
regeneration. All 160 prediction, RPC and specification cases passed
afterward. The SDK matched fresh generation and API compatibility passed.
The audit still reports CVE-2026-137940 with no fix version.

### Interrupted listener startup

- [x] Reproduce failed and cancelled startup after secure binding.
- [x] Register shutdown before starting the listener and verify normal drain.
- [x] Verify release with a real server, lifecycle tests and mutation checks.

Review of 8afaa147 found that the stop callback was missing during startup.

#### Review of 8afaa147 against 6128425b

| Pass | Evidence | Result |
| --- | --- | --- |
| 1 | models.html refreshes registry selection and preserves it on refusal | Clean |
| 2 | grpc-contract.sh compares independently generated Python and Java sources with packages | Clean |
| 3 | Both watches close nested streams and training publishes cancellation before removal | Clean |
| 4 | All 19 calls authenticate, eight check creator privileges, reconnects revalidate tokens | Clean |
| 5 | ci-pipeline.yml isolates PR cancellation from push and dispatch runs | Clean |
| 6 | grpc_jobs.py registers accepted jobs before storing shared replay receipts | Clean |
| 7 | history_sync.py batches by the active SQLite limit and rechecks after flush | Clean |
| 8 | Both prediction endpoints declare typed 413 responses and enforce upload limits | Clean |
| 9 | safe_download.py revalidates each redirect and strips cross-origin credentials | Clean |
| 10 | grpc_listener registered shutdown after awaiting startup | Finding, reset streak |

The startup failure and cancellation tests both observed zero stop calls before
the fix. The running listener case passed. All 105 RPC unit tests passed after
the change. A local probe interrupted 16 real TLS listeners before start returned
and rebound every port while retaining the server objects. This probe used a
fault injection hook. Container integration, shared chaos, stress, load and
repeatability must run on the repaired revision.

A clean mutmut run killed all four startup helper mutants. The existing
incremental cache missed their test mapping. Format, lint and type checks
passed. The dependency audit still fails on Pillow CVE-2026-137940.

### Model path rejection order

- [x] Reproduce forbidden paths being treated as invalid filename stems.
- [x] Check confinement before deriving names on HTTP and gRPC.
- [x] Verify allowed invalid stems, outside paths and valid model loading.

HealthScanAI 0720655 passed five parity, 16 chaos and six load cases on
2f24005b. Its first eight-worker Python suite failed on one forbidden
path. Python 3.13 inferred a dot stem and returned 400 before checking
confinement. Five HTTP and RPC cases reproduced the error. Explicit
aliases still validate at the boundary. Only allowed paths supply stems.

After the repair all 206 focused cases, 2,757 Python tests and 137 browser
tests passed. Mutmut killed all ten model_load_name mutants. Formatting,
lint and types passed. The Pillow audit still blocks make check.

- [ ] Run the two new live denied-path cases and repeat the full suites
  including stress, load and chaos on the combined revision.

### Detect lost stream events in unit tests

- [x] Identify the six job event mutations that timed out on CI run 52501403024.
- [x] Reject invalid events and bound waits for subscription and delivery.
- [x] Verify normal, terminal, disconnected, concurrent and overflowing streams
  and rerun the job event mutations.

### Offline download mutation tests

- [x] Identify the two mutations that remove the injected HTTPX transport.
- [x] Check the exact transport and prevent real requests during unit tests.
- [x] Verify both missing-transport mutations fail without external I/O.

### Foreign idempotency state

- [x] Identify the mutation that treats any request-state value as a reservation.
- [x] Verify non-reservations pass through without completing or releasing a key.
- [x] Run HTTP middleware tests and reservation mutations.

Run 52501403024 on 98dce591 reported 15 API mutation timeouts and one
surviving logger mutation. Nine timeouts now fail assertions locally.
No mutation threshold or runner timeout changed.

| Scope | Unit cases passed | Mutants killed |
| --- | ---: | ---: |
| Job event delivery and overflow | 10 | 14 |
| Download transport and redirect handling | 73 | 43 in _fetch |
| HTTP replay and malformed request state | 36 | 10 in _reservation |

Format, lint, types and secret scanning passed. All 2,759 non-browser,
non-image Python cases passed at eight workers but Docker timed out removing
the OpenBao container. That suite failed. The dependency audit still stops
on Pillow CVE-2026-137940. Six middleware timeouts and the argument-clearing
mutant remain unresolved.

HealthScanAI 0720655 with temporary pins to 98dce591 passed both full
transport exercises. Three other parity cases timed out waiting for Uvicorn
under concurrent disk load. Do not count this as a repeatability pass.
The hosted HealthScanAI job lost contact with its workstation runner.

### HTTPX handler argument contract

- [x] Confirm the surviving mutation assigns None instead of an empty tuple.
- [x] Verify downstream capture handlers receive an empty tuple after both
  successful and refused requests, including a newly configured logger.
- [x] Check the failing mutation, normal tests and the full mutation gate.

A separate copy of the API with record.args set to None failed three
assertions, covering HTTP 200 and 403 and a newly configured logger.
The unmodified implementation passed all 32 logging cases. The full
make mutation command passed with no survivors or uncovered mutants.
The existing gate counts timeouts as detections. No thresholds changed.

| Scope | Killed | Timed out |
| --- | ---: | ---: |
| API | 2083 | 8 |
| Models | 281 | 14 |
| UI build scripts | 30 | 0 |
| Browser JavaScript | 233 | 1 |

Six API timeouts affect replay middleware and two affect pagination.
All prior stream, HTTPX and download findings were killed. Formatting,
lint and types passed. The Pillow audit still blocks make check.

The separate HealthScanAI 0720655 chaos and load suites at classifier
98dce591 completed successfully with 16 and six cases respectively.
Docker completed the delayed teardown. Three earlier parity startup
failures remain open. HTTP remains the default pending paired measurements.

### Cursor progression checks

- [x] Reproduce timeouts for page_by_name mutants 16 and 29 in the full run.
- [x] Bound both consumer tests by the expected number of items and assert
  each page, presence of intermediate cursors and absence of a final cursor.
- [x] Verify both faulty cursor implementations fail assertions.

All 85 paging cases passed. A clean run killed all 32 page_by_name
mutants, including 16 and 29. Formatting, lint and type checks passed.
The Pillow audit still blocks make check.

### Isolated verification of 84d70fb8

HealthScanAI 0720655 used temporary schema pins in a separate checkout.
All five parity, 16 chaos and six load cases passed with unchanged
deadlines and no simultaneous classifier test suites. The earlier
Uvicorn and Docker teardown timeouts still need repeatability checks.

Four synthetic-image pairs ran with make cnn-grpc-benchmark. Each pair
returned matching results and passed the CPU and peak memory ceilings.
None passed every operation. Health missed p95 and throughput in pairs
1, 2 and 4. Prediction missed p95 in pair 3. The host was shared and
I/O pressure varied. Keep HTTP as default and the published pins unchanged.

| Pair | First | Operation | HTTP p95 ms | gRPC p95 ms | HTTP calls/s | gRPC calls/s |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 1 | HTTP | health | 6.199 | 9.467 | 966.37 | 639.61 |
| 1 | HTTP | models | 8.494 | 6.580 | 596.31 | 869.07 |
| 1 | HTTP | discover | 7.495 | 7.339 | 643.63 | 672.43 |
| 1 | HTTP | datasets | 33.509 | 26.105 | 155.19 | 192.71 |
| 1 | HTTP | dataset-info | 122.807 | 73.728 | 43.30 | 74.47 |
| 1 | HTTP | predict | 73.593 | 53.007 | 90.66 | 120.69 |
| 1 | HTTP | compare | 73.022 | 62.148 | 64.11 | 76.34 |
| 2 | GRPC | health | 5.046 | 13.219 | 1126.04 | 500.60 |
| 2 | GRPC | models | 6.548 | 13.021 | 778.64 | 469.05 |
| 2 | GRPC | discover | 6.223 | 22.225 | 733.12 | 320.45 |
| 2 | GRPC | datasets | 36.847 | 39.622 | 150.21 | 138.68 |
| 2 | GRPC | dataset-info | 81.141 | 119.237 | 58.42 | 48.52 |
| 2 | GRPC | predict | 66.199 | 67.679 | 75.96 | 81.08 |
| 2 | GRPC | compare | 87.189 | 109.847 | 55.49 | 44.69 |
| 3 | GRPC | health | 14.610 | 12.085 | 466.75 | 596.46 |
| 3 | GRPC | models | 28.192 | 11.532 | 303.86 | 533.60 |
| 3 | GRPC | discover | 23.076 | 12.303 | 415.52 | 458.36 |
| 3 | GRPC | datasets | 38.568 | 30.368 | 146.36 | 182.82 |
| 3 | GRPC | dataset-info | 89.202 | 66.526 | 57.46 | 78.20 |
| 3 | GRPC | predict | 42.267 | 44.268 | 126.57 | 137.42 |
| 3 | GRPC | compare | 54.453 | 52.483 | 81.80 | 85.33 |
| 4 | HTTP | health | 7.498 | 14.944 | 1066.13 | 508.68 |
| 4 | HTTP | models | 9.744 | 9.524 | 614.43 | 720.85 |
| 4 | HTTP | discover | 7.888 | 7.813 | 696.10 | 665.55 |
| 4 | HTTP | datasets | 33.491 | 34.686 | 161.90 | 165.44 |
| 4 | HTTP | dataset-info | 93.633 | 98.579 | 53.00 | 58.45 |
| 4 | HTTP | predict | 63.510 | 61.057 | 104.72 | 93.08 |
| 4 | HTTP | compare | 88.411 | 78.309 | 59.37 | 61.39 |

| Pair | Classifier CPU time ratio (gRPC / HTTP) | Peak memory ratio (gRPC / HTTP) |
| --- | ---: | ---: |
| 1 | 0.993 | 0.945 |
| 2 | 0.923 | 0.834 |
| 3 | 0.960 | 0.959 |
| 4 | 0.927 | 0.959 |

### Cross-transport model cursors

- [x] Review e08a603e. The unit case constructed the second cursor
  manually, and slow-consumer coverage omitted the first delivery deadline.
- [x] Use returned cursors across both listeners in both directions.
- [x] Compare each page with the original registry and check stream timing.

Review of e08a603e against 6128425b found no replay defect. The two
test gaps above reset the review count. The live model lifecycle case
now passes a real HTTP cursor to gRPC and the RPC cursor back to HTTP.
Both pages must match the registry, including the final absent cursor.
The slow-reader deadline now also covers the initial snapshot.

On e08a603e, HealthScanAI 0720655 passed five parity, 16 chaos and six
load cases with temporary pins. Classifier runs 1 through 10 each passed
48 JavaScript, 2,759 Python, 137 browser and 125 image tests. Python,
browser and image tests used eight workers with separate Docker phases.
No deadlines were extended.

After the additional test changes, 11 focused cases and 125 image cases
passed using the unchanged e08a603e runtime. Mutmut killed all 51 selected
cursor, paging and event mutations. Formatting, lint and types passed.
The prior ten-run count applies only to e08a603e. The Pillow audit still
blocks make check.

### Verification at 42d1dd84 against 6128425b

- [x] Exchange real model cursors between both listeners.
- [x] Verify every RPC through the live client and check negative outcomes.
- [x] Repeat the classifier suites ten times after the last test change.
- [ ] Capture provisioning and import timings together during a cold failure.
- [ ] Pass all adoption thresholds in both orders on an isolated quiet host.
- [ ] Resolve the middleware mutation review and Pillow audit, then verify hosted CI.

HealthScanAI 0720655 used temporary contract pins. The classifier image was
`sha256:1d69d7f5aa6c5edcb52a6c2f79f70aaa82a5c5360436831f5360c9db0f7efb07`.
A disposable client listener recorded method names and final status codes.
Every method declared in classifier.proto returned OK and UNAUTHENTICATED
in separate calls, including both streams. The parity suite separately
checked application outcomes. The committed client pins remain unchanged.

| Coverage | Evidence |
| --- | --- |
| Unit | Passed 48 JavaScript and 2,759 Python tests per run across the classifier suites. |
| Integration | Passed 137 Chromium and 125 image cases per run. |
| Positive | Passed five parity cases including HTTP rollback and live cursor handoff. |
| Negative | All 19 methods rejected missing credentials. |
| Stress | Concurrent inventory and stream delivery cases passed. Cold readiness remains open. |
| Chaos | Passed 16 client cases. |
| Load | Passed six client cases. The relative adoption benchmark failed. |
| Mutation | 2,629 killed, no survivors. The gate counted 21 timeouts as detections, six API, 14 models and one JavaScript. |

A browser run failed with ERR_NETWORK_CHANGED during host Docker network
changes. The count restarted with make test-e2e-isolated. Runs 1 through
10 passed with eight workers for Python, browser and image suites.
All 51 selected cursor, paging and event mutations were killed.

#### Channel comparison

Each arm used four workers, one warmup and 100 calls per operation. The
disposable variant disabled channel retries. Each cell lists HTTP then gRPC.

| First transport | Channel | Health p95 (ms) | Health calls/s |
| --- | --- | --- | --- |
| HTTP | Stock | 3.91 / 9.71 | 1291 / 645 |
| HTTP | Retries disabled | 3.10 / 11.66 | 1458 / 692 |
| gRPC | Retries disabled | 4.55 / 9.44 | 1070 / 784 |
| gRPC | Stock | 4.57 / 6.72 | 1265 / 911 |

All four arms missed both health thresholds. HTTP health is public and
gRPC health requires authentication. Keep HTTP as default and retain the
existing channel settings. The third pair timed out before measurement.
The fourth pair did not run.

The failed launch took about 184 seconds from the Testcontainers start
message to the first Uvicorn server log, including container provisioning.
Model loading began later. A separate instrumented parity run passed all
five cases within the existing readiness deadlines. Three concurrent
launches spent 42.41–42.52 seconds importing the app, including 38.78–38.97
seconds importing TensorFlow. Application startup took about three more
seconds. This run did not reproduce the failure.

#### Review record

Ten scoped reviews passed on 42d1dd84 only. The Pillow audit failed on
CVE-2026-137940 with no fixed version listed for Pillow 13.0.0.

1. Cursor interoperability passed. test_grpc_trial.py:704–718 and test_keycloak_stack.py:1189–1209 exchange the actual cursors and compare registry slices.
2. Stream delivery passed. test_job_events.py:37–54,120–147 checks initial delivery, overflow, cancellation and EOF.
3. Replay passed. idempotency.py:233–259 ignores foreign state, releases interrupted receipts and publishes only after successful sends. grpc_jobs.py:29–49 checks replay before dispatch.
4. Build generation passed. proto/hatch_build.py builds Python sources during packaging. scripts/grpc-contract.sh:24–63 checks generator hashes and compares the packaged Python and Java outputs.
5. Registry identity passed. model_paths.py:15–25 confines paths before deriving names. utils.js:153–154 encodes aliases and app.js:29–45 protects explicit selections.
6. Authorization and shutdown passed. grpc_trial.py gates all 19 calls, requires creator access on eight, verifies client certificates and registers shutdown before start.
7. CI event isolation passed. ci-pipeline.yml:14–23,132–152,327–370 separates pushes from PRs, verifies RPC artifacts and builds local images. Existing publish.yml lacks an explicit triggering revision pin. Track separately.
8. Redaction passed. safe_download.py:129–157 strips credentials across origins. logging_setup.py:41–54 clears URL arguments before propagation. test_structured_logging.py checks both handler paths.
9. History writes passed. crud/history_sync.py:64–107 batches queries by the active SQLite limit and rechecks duplicates under the write lock.
10. Prediction limits passed. upload_limit.py:33–38 rejects oversized comparisons before inference. openapi.json:3820,4079 declares both 413 responses and grpc_trial.py maps them to RESOURCE_EXHAUSTED.
