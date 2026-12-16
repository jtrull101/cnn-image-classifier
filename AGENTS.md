# Repository Guidelines

Instructions for contributors and coding agents. `CLAUDE.md` imports this file, so edit rules here.

## Project Structure

UV-managed Python monorepo: a generalized CNN image classifier, originally for Alzheimer's MRI
staging. Python 3.12 to 3.13.

- Libraries live under `packages/*`: `config`, `utils`, `data`, `models`, `training` and `cli`.
- The FastAPI application lives in `apps/api`. It is an application, not a library.
- Package dependency order: `config` → `utils` → `data` → `models` → `training` → `api`. `cli` uses
  all packages.
- Docs are in `docs/`, shared scripts in `scripts/`, sample images in `images/`, and project-wide
  settings in `pyproject.toml` and the `Makefile`.

## Commands

- `make help` lists every target. A target appears there when its rule has a `## description`.
- `make sync` installs all dependency groups. `make build` builds every package and the app.
- `make format`, `make lint` and `make typecheck` run Ruff and Pyright. `make security` runs gitleaks,
  pip-audit and semgrep (needs `gitleaks` installed and network access).
- `make check` runs format, lint, type check and tests.
- `make install-hooks` points Git at `.githooks`. Its pre-commit hook runs `make format-check`, `make lint`
  and `gitleaks git --staged`, and blocks the commit if any fails (`make format` fixes formatting).
- `make test` runs the test suite. Scoped targets: `make test-api`, `test-config`, `test-utils`,
  `test-data`, `test-models`, `test-training` and `test-cli`.
- `make mutation` mutation-tests the guarded API and models modules (listed in their `pyproject.toml`)
  and fails if any mutant goes undetected; CI runs it.
- `make test-e2e` runs the Playwright browser tests (`make install-playwright` first); CI runs them.
- `make openapi` regenerates `apps/api/openapi.json`, the committed spec clients generate SDKs from.
  Run it with any route or schema change; a unit test fails while it is out of date.
- `make up` and `make down` start and stop the Docker Compose stack. `make up-local` adds a throwaway
  Keycloak, to run the classifier on its own.
  `uv run python apps/api/run_api.py` runs the API without Docker.
- A single file: `uv run pytest path/to/test_file.py -v`.

## Code Style

- Line length is 100. Public functions and methods need type hints.
- Use absolute imports and double quotes (enforced by Ruff).
- Names: `snake_case` for modules and functions, `PascalCase` for classes, `ALL_CAPS` for constants,
  and `feat/<summary>` or `fix/<issue>` for branches.
- Fix lint and type findings in the code. Do not add `noqa`, `type: ignore` or new ignore settings.

## Testing

- Markers: `unit`, `integration`, `smoke`, `slow`, `serial`, `requires_gpu`, `requires_data` and
  `e2e`. A test with no `unit`, `integration` or `slow` marker is marked `unit` automatically.
- Unit tests may mock and do no real I/O. Set `pytestmark = pytest.mark.unit` at the top of the file.
- Integration tests live in a separate directory, use real dependencies (Testcontainers for external
  services) and do not mock.
- Tests run in parallel (`-n=4`, set in `pyproject.toml`; the PR workflow uses `-n auto`).
- Tests that share an expensive session fixture need `pytest.mark.xdist_group("<name>")` in the
  module's `pytestmark`, so one worker runs them.
- Coverage covers all `img_classifier_*` packages. New code needs tests; do not delete tests to meet
  coverage.
- Use temporary directories and fixtures for I/O. Test split logic, shapes and error cases.

## Training

- Every model is sized to the free GPU memory or RAM before it is built
  (`img_classifier_models/sizing.py`, ADR 21): the batch shrinks first, then an `auto`
  architecture. No pretrained or ImageNet weights.

## API Conventions

- Routes are served under `/api/v1` only (`API_PREFIX` in `app.py`); a breaking change goes into a new
  prefix, never into `v1` (`make api-breaking` fails it). Lists take an opaque `cursor` and return
  `next_cursor` (`pagination.py`); `skip` is for old clients.
- The TypeScript/Angular client in `sdk/typescript` is generated from `apps/api/openapi.json` (`make sdk`);
  never edit it by hand. UI code calls the API only through it. It is published to GitHub Packages as
  `@jtrull101/api-client` when an `sdk-v<version>` tag is pushed (`publish-sdk.yml`).
- `/api` requests need a Keycloak access token (`Authorization: Bearer`). Changing models, datasets
  or training jobs needs the creator role. `IMG_CLASSIFIER_AUTH_DISABLED=true` turns this off for
  development and tests. See `docs/SSO.md`.
- `/health` needs no authentication.
- Every error response is an RFC 9457 `application/problem+json` document (`problem.py`): `type`,
  `title`, `status`, `detail` (a readable string), `instance`, plus `code` or `errors` when they apply.
  Raise `HTTPException`, or `ProblemError` for a machine-readable `code`; never build error bodies by hand.
- Logs are JSON, one object per line, with a `trace_id` (`logging_setup.py`). A valid `traceparent` header
  sets it; the response returns it as `X-Trace-Id`. Never log query strings, headers or secrets.
- Every request is an OpenTelemetry span with latency, request-count and active-request metrics
  (`telemetry.py`, ADR 18). They are exported over OTLP/HTTP only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
  The SDK is held at 1.45 until FastAPI stops importing `opentelemetry._logs`.
- Routes that start work (`/training/start`, `/datasets/download/url`, `/datasets/download/kaggle`) accept an
  `Idempotency-Key` header (`idempotency.py`, ADR 19): a retry with the same key and body replays the first
  response. Add `dependencies=[Depends(idempotency)]` and `IDEMPOTENCY_RESPONSES` to any new route that starts work.
- `/ws` is the WebSocket for real-time training progress. It needs the same token and closes the
  connection with code 1008 without it.
- `GET /api/v1/training/jobs/{job_id}/events` and `GET /api/v1/datasets/download/{job_id}/events` stream a
  job's status as Server-Sent Events: the current state, each change, then a terminal event
  (completed, failed, or for training also cancelled). They need the same token and answer 404
  for an unknown job. Clients should use them instead of polling the status routes.
- Client-supplied dataset paths and names must stay inside the datasets directory
  (`dataset_paths.confine`), and client-supplied URLs are fetched only through `safe_download`.
- Model files are found in `IMG_CLASSIFIER_MODEL_DIR` or `~/.local/share/img_classifier/models/`.

## Configuration and Security

- Copy `.env.example` to `.env`. Key variables: `IMG_CLASSIFIER_OIDC_ISSUER_URL`,
  `IMG_CLASSIFIER_MODEL_DIR`, `IMG_CLASSIFIER_WORKING_DIR` and `IMG_CLASSIFIER_MAX_UPLOAD_BYTES`.
  Never commit `.env` or other secrets.
- Do not commit model weights unless intended; put them in `apps/api/static` if needed.
- Dependencies are pinned to exact versions and locked in `uv.lock`; add them with `uv add`.
  Renovate proposes upgrades.

## Commits and Pull Requests

- Commit messages are imperative with a summary of about 50 characters, for example
  `Add path traversal guard to model loader`. Group related changes.
- Before opening a PR, `make check` must pass. Update `docs/ARCHITECTURE.md` if the structure
  changed.
- PR descriptions say what changed, why and how it was verified. Add sample output or screenshots when
  API responses or visuals change.
