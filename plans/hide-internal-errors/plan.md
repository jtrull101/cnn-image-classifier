# Keep internal error text away from clients

Failures returned the raw exception text (file paths, SQL, library messages).

- [x] Failing tests, one per site (`test_error_leaks.py`).
- [x] Fixed messages for: model load, prediction and dataset analysis (500s), history sync errors,
  training job errors and download job errors. `DownloadRefused` messages are written for clients,
  so they still pass through. Full details stay in the server log.
- [x] Batch prediction items report only deliberate refusals; anything else is "Prediction failed".
- [x] Model load: the `403` no longer lists the allowed directories and the `404` no longer echoes the
  path. Both are logged.

The other model routes still return `str(e)`: those are the model manager's own messages, naming only
the model the client asked for.
