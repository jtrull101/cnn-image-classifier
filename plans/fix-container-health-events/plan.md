# Wait for the container by event, not by polling

Goal: the container fixture no longer polls `/health` with a sleep.

- [x] Failing tests: the wait ends on the startup message (also when split across log chunks), fails at once when the container exits, fails at the deadline, and `/health` must answer 200.
- [x] `_wait_for_startup` reads the container's log stream; a timer closes it at the deadline.
- [x] One `/health` request checks the mapped port after startup.
- [ ] The live container tests pass against a real container.

Decisions:

- The startup message, not Docker's health status: the image's `HEALTHCHECK` runs every 30 s, so a healthy event would add up to 30 s to every run.
- The message is uvicorn's `Application startup complete`, logged after the lifespan, which loads the model.
