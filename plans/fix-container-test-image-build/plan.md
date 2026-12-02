# Build the container test image outside the test timeout

Goal: `make test` and `make check` no longer fail locally with a timeout when the Docker image has to be rebuilt.

Cause: the image was built inside the first container test's setup, so a cold build and the app's start-up shared that test's 300 s limit.

- [x] Failing tests: the targets that run container tests build the image first, with the fixtures' tag and Dockerfile; the target succeeds without Docker.
- [x] `make test-image` builds the image; the test, coverage, integration, API and check targets depend on it.

Decisions:

- The timeout stays at 300 s. A longer one would hide a slow build.
- The fixture still runs `docker build`, which now reuses the layer cache, so a plain `pytest` run still works.
- Left alone: the fixture polls `/health` with a sleep. Replacing it with Docker's health events is separate work.
