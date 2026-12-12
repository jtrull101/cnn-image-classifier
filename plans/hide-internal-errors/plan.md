# Keep internal error text away from clients

Failures returned the raw exception text (file paths, SQL, library messages).

- [x] Failing tests, one per site (`test_error_leaks.py`).
- [x] Fixed messages for: model load, prediction and dataset analysis (500s), history sync errors,
  training job errors and download job errors. `DownloadRefused` messages are written for clients,
  so they still pass through. Full details stay in the server log.
- [ ] Not covered: `404` details built from `str(e)` in the model routes, and the `403` that lists
  the allowed model directories.
