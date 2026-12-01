# Security and routine dependency updates

Goal: clear every open dependency alert and apply the pending non-major updates in one tested change.

- [x] Pin the patched versions and lock them.
- [x] Apply the grouped Python, uv and coverage comment action updates.
- [x] Install `httpx2`, which Starlette's test client now requires.
- [x] Compare the lockfile with every open alert and run `pip-audit`.
- [x] `make check` passes.

Decisions:

- One change instead of one PR per alert, so the versions are tested together.
- `numpy` stays on 2.4 because 2.5 needs Python 3.12.
- Python 3.11.5 is the minimum (ADR 0003).
