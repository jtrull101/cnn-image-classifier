# Run the image-building tests in the Docker job

## Problem

Quality Gates failed on a fixture teardown `ReadTimeout` (Docker call, 60 s) in 4 of the last 14 PR
runs, including two attempts of #162 in a row. It was always the end of a module that holds containers
(`test_nginx_sso.py` edge, once `test_openbao_credentials.py`), and the tests themselves passed
(1577 passed, 1 error). It began with #155, which made the image 13 GB.

Cause: `-n auto` runs the image tests (`test_live_api`, `test_compute_device_image`,
`test_image_contents`, `test_gpu_compose`, `test_keycloak_stack`) beside the other container tests
on one runner and one Docker daemon. Building the image stalls the daemon, and a `stop` call from
another worker gets no answer for 60 s.

## Fix

Not a longer timeout or a retry. Give the image tests their own runner and daemon.

- [x] Test first: 7 failed (marks missing, Quality Gates not excluding, no Docker-job run)
- [x] Mark `image` registered in `pyproject.toml` and added to the five modules
- [x] Quality Gates run `-m "not e2e and not image"` (1531 tests); the Docker job runs
  `-m image -n0` (50 tests) after its own build and start check
- [x] Quality Gates passes and the Docker job runs the image tests (53 passed on `main`, 2026-12-16)

The build in the Docker job's first steps and the one in the tests do not share a cache (different
builders), so that job now builds twice. Its time is recorded below once measured.

## Follow-up: wait for the socket, not the lifespan (2026-12-14)

The Docker job failed twice with `ConnectionResetError` on the first `/health` of a container that
`start_api` had just started (PR #170, and once locally). `_wait_for_startup` returned on
"Application startup complete", which uvicorn logs during the lifespan, before it opens the
socket. A request sent on that line reaches Docker's port proxy with nothing listening.

- [x] Test first: a log with only the lifespan line must not count as started (it did)
- [x] Wait for "Uvicorn running on", which uvicorn logs after it is listening: still an event on
  the log stream, no polling, no retry

## Follow-up: one worker for the shared image (2026-12-16)

`test_json_logs_image.py` used the image through `run_api` without the `live_api` group, so a
second worker removed the image when it finished and three tests failed in local `make check`. CI
did not see it (`-n0`).

- [x] Test first: every module using a shared image fixture must be in the group (1 failed)
- [x] Add the group
