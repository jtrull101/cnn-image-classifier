# Prediction archive sync

Keep successful records when another item in the same import fails, and
apply the existing image-hash duplicate rule consistently within a request.
This supports feature 5.3 in the FastAPI UI plan.

- [x] Reproduce duplicate inserts and a rejected row poisoning later writes.
- [x] Track only successful writes, and restore the database session after failures.
- [x] Test successful, rejected and repeated rows in one real container.
- [x] Verify the affected code with mutation testing and make check.

Use isolated SQLite sessions for positive and negative unit cases. Stress the
hash index with repeated rows. Inject a database constraint violation in the
middle of a request and verify recovery. Replay a committed record 400 times
with 20 clients and require zero errors and p95 under two seconds, matching the stack test budget.
No change to the default history visibility or database schema.

The archive access model remains undecided. Session labels are filters supplied
by the caller. They cannot prove ownership. Keep the public UI pending that decision.

## Verification

| Coverage | Result |
| --- | --- |
| Unit and positive | Passed hashless inserts, deduplication and UTC round trips |
| Negative | Passed malformed fields and private database error responses |
| Stress | Passed 1,000 repeated hashes with one insert |
| Chaos | Passed recovery after a real constraint failure during flush |
| Integration and load | Passed mixed imports and 400 replays in the API container |
| Mutation | Killed all 19 history sync mutants without timeouts |

The full check passed 2,216 tests at 96.80% coverage. The full mutation gate
passed with 21 API and 14 model timeouts outside the new module. SDK generation
and the API compatibility check passed. Concurrent first writes across requests
remain outside this change.

## Combined archive verification on 6128425b

Integrated 74c86926 and ea5b4734 without changing archive visibility.
Both live scenarios passed on image 423521ea9892, including 400 filtered
exports, 400 repeat imports and migration from empty and prior schemas.
All 28 live and 111 focused unit tests passed. Mutation testing killed 36
ordering and 19 sync mutants. The API compatibility and SDK checks passed.
The combined make check stopped at Pillow CVE-2026-137940. The earlier full
suite results above apply to the individual branches.
