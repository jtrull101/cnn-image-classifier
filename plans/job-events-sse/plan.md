# Job events over Server-Sent Events

Goal: clients follow training and dataset-download jobs without polling. Requested by
health-scan-ai, which generates a Java client from `apps/api/openapi.json`.

- [x] Failing tests: the event hub, the two endpoints (streamed through ASGI), the epoch callback and the spec.
- [x] `job_events.py`: `JobEventHub` and `stream_job_events`; streams wait on a queue, nothing polls.
- [x] `GET /api/training/jobs/{job_id}/events` and `GET /api/datasets/download/{job_id}/events`.
- [x] Status changes publish events; deleting a training job publishes `cancelled`.
- [x] `EpochProgressCallback` feeds `progress`, `current_epoch` and `current_metrics` during single runs.
- [x] Spec: SSE item schema, JSON `ErrorDetail` for 401 and 404; `make openapi`.

Decisions:

- FastAPI's built-in `EventSourceResponse`: yielding the status model puts `itemSchema` with the status schema in the spec.
- Errors are JSON, not event streams: a dependency raises the 404 before the stream starts, and the spec names `application/json` for them.
- Bounded queue per stream (64): a slow client loses old events, never the newest, so the terminal event always arrives.
- Optimisation runs do not report epochs: they run many short trials, so epoch progress is not meaningful.
- Events are in-process, like the job stores, and are lost on restart. Several workers would not share them.
- Known and unchanged: DELETE does not stop a running training thread; it removes the job and now announces `cancelled`.
