# Keep logging enabled after startup migrations

Goal: running the Alembic migrations at startup must not silence uvicorn's and the app's loggers.

- [x] Failing test: a logger created before `init_db()` still logs after it.
- [x] `alembic/env.py` calls `fileConfig(..., disable_existing_loggers=False)`.

Decisions:

- Found while replacing the container fixture's `/health` polling: after the first migration the container never logged `Application startup complete`, because `fileConfig` disabled uvicorn's logger.
