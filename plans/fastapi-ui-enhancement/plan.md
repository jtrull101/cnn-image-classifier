# FastAPI UI enhancement

## Goal

A full-featured web interface for the classifier API: model comparison, batch processing, history and
analytics.

## Where the detail is

[`tracker.json`](tracker.json) is the project's original tracker, moved unchanged from the
repository root. It holds the phases, features, validation commands and session log. Some of its
commands predate the current `Makefile`.

## Steps

These statuses are copied from the tracker and were not re-verified.

- [ ] Phase 0 (in progress in the tracker)
- [x] Phase 1
- [x] Phase 2
- [ ] Phases 3 to 7

## Decisions

- `features.json` is now a short index of features; this plan keeps the detailed tracker.

## Feature 7.1 container test entry point

- [x] Add a Docker-required image suite target using the existing integration markers.
- [x] Exercise startup and prediction with no model visible in an isolated container.
- [x] Check real Keycloak model access, the WebSocket handshake and the complete suite.

Preserve the existing loaded-model image tests. Use a read-only empty mount
over the bundled model directory for the empty-registry case. This tests the
runtime condition only. The following step replaces the mount with a separate weight-free artifact.
Unit checks cover Make wiring. Integration, positive and negative cases cover
startup, authentication and the prediction error. Existing concurrent requests
and issuer loss cover load, stress and chaos. No production mutation target changes.

All 194 Makefile tests passed. Separate fault injections detected omitted
Docker preflight, missing tag cleanup and loss of the pytest exit status.
The first empty-registry setup passed tmpfs twice to Testcontainers. With
the read-only directory mount, all 81 image tests passed, including real
Keycloak role checks, WebSocket handshakes, concurrent script calls and
issuer loss. The API returned a 404 problem document for a valid JPEG
without a loaded model and continued to answer health checks.

The first full check hit Docker socket timeouts during Ryuk creation,
followed by a name conflict. It removed its test image.
A fresh run with unchanged concurrency and deadlines passed all 2,200 tests
with 96.87% coverage. The Docker startup contention remains unresolved.

## Weight-free container artifact for feature 7.1

- [x] Reproduce the bundled file in a build requesting no weights.
- [x] Produce an empty registry without masking bundled files at runtime.
- [x] Check the filesystem, health, prediction refusal and default image behavior.

Keep the model-bearing production build as the default. Use a separate
application source stage after dependency installation so the large runtime
layers are shared. Use the existing image fixture group and Testcontainers.
Negative checks must catch packaged weights and unsupported build options.
Load and chaos coverage remain in the authenticated suite. No application
logic changes require additional runtime mutation tests.

The previous build still exposed the bundled Keras model when requested
without weights. The application stage now filters the API and workspace
package copies before they enter the final image. Build inputs and local
builder caches can still contain weights. The regular image keeps its model.

All 81 container cases passed, including startup without a mount and the
usual loaded-model predictions. The file check also inspects HDF5 model
metadata in dependencies because h5py ships plain HDF5 sample datasets.
Six injected model cases failed the probe and a plain dependency dataset
passed. An invalid BUNDLE_MODELS value failed the application stage.
All 223 Makefile and dependency-pin tests passed.

## Isolate Docker image checks from other container fixtures

- [x] Reproduce overlapping fixture startup during the local full check.
- [x] Run complementary pytest groups in separate phases and merge coverage.
- [x] Verify both phases propagate failures and the full suite passes.

The local combined run hit Docker socket timeouts creating three Ryuk
containers, then name conflicts. The dedicated image suite passed. Follow
the existing CI partition while retaining project-wide parallelism within
each phase, the full test set and the same coverage requirements.

All three phase tests failed against the old single invocation. Both injected
failures now propagate and the second phase appends coverage. The full check
passed 2,126 non-image tests and 81 image tests with 96.77% combined coverage.
The 2,207 distinct passing IDs match the independent collection count.
A single passing run does not establish that unrelated Docker contention
cannot recur.

## Authenticated empty-registry parity

- [x] Keep the gRPC and container test branches compatible without dropping either regression suite.
- [x] Verify the empty model list, absent selection and prediction failure on both transports.
- [x] Prove a real service token and client certificate still permit reads after the rejection.

Start an isolated Keycloak stack with the weight-free image. The existing
direct Testcontainers check remains independent. Exercise integration,
positive and negative outcomes. This adds no production mutation target,
dependency, stress or load behavior. The image suite still exercises
issuer faults and concurrent callers.

The cached image build passed `make check` with 2,126 non-image tests and
82 image tests at 96.89% combined coverage. The first run passed all 82
image cases but Docker timed out starting Ryuk for OpenBao and nginx
after a cold build. Cold-build contention remains open.
