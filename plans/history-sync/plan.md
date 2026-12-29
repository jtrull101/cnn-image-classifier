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

## Dashboard integration on 15a1abf6

- [x] Reproduce invalid rows, partial writes and offset conversion failures.
- [x] Reject UTC overflow per row and accept later valid records.
- [x] Move blocking queries on all five history routes to FastAPI worker threads.
- [x] Flush the first accepted insert before using savepoints for later rows.
- [x] Reserve each hash after the savepoint succeeds and commit the batch once.
- [x] Verify rollback and report 503 when storage cannot commit.
- [ ] Pass the full check after the Pillow audit clears.

Two live workloads timed out with synchronous SQL on the event loop. Moving
the handlers to workers alone still left 101 commits for 101 setup records
and the import timed out under disk contention. A savepoint failure initially
reserved the failed row's hash, skipping its correction. SQLite needs a real
outer write before the first savepoint or its release can commit a row early.
The archive remains shared. The concurrent first-write gap is covered below.

| Coverage | Result |
| --- | --- |
| Unit | All 2,394 passed, including one commit for 101 rows and calls off the event loop. |
| Positive and negative | Invalid rows, duplicate hashes, offsets and UTC overflow passed. |
| Integration | All 32 live cases passed on image 0368df5757fb after checking six source hashes. |
| Stress and load | 400 replays and 400 ordered exports with 20 clients each passed the two-second p95 limits. |
| Chaos | Flush, savepoint and final commit faults preserved recovery and accurate outcomes. |
| Mutation | Killed 19 sync and 36 ordering mutants. Five route scheduling and five transaction or status changes each failed a focused test. |

Ruff, Pyright, strict documentation, SDK generation and API compatibility passed.
The full check stopped at the Pillow 13.0.0 audit for CVE-2026-137940.

### Concurrent first submissions

- [x] Reproduce a stale hash lookup and simultaneous first submissions.
- [x] Keep one synced row per nonempty digest without altering normal predictions.
- [x] Verify prior duplicates, hashless imports, mixed batches and concurrent replay.

At bdc40c61, 14 of 20 simultaneous first submissions reported an insert.
A writer now rechecks the digest against other IDs after flushing its own
uncommitted row under SQLite's writer lock. An earlier match discards only
the new row. Ordinary predictions and existing duplicates remain intact.
This relies on SQLite writer serialization. Reassess for any other backend.

| Coverage | Result |
| --- | --- |
| Unit, positive and negative | 126 focused and 2,398 total unit tests passed, including stale lookups with one or two prior rows and a later valid write. |
| Stress | Ten bursts of 20 first submissions with the current module mounted read-only each produced one winner. |
| Integration and load | All nine packaged history cases passed on 4a75837e039f, including 20 first submissions, 400 replays and 400 exports. |
| Chaos | Failed flush, savepoint and final commit recovery passed. |
| Mutation | All 31 history sync mutants killed. |

The full check stopped at the Pillow 13.0.0 audit (CVE-2026-137940).

### Partial imports containing malformed Unicode

- [x] Reproduce an unencodable hash during lookup and a name that breaks the response after commit.
- [x] Validate text at the boundary and preserve valid rows, including supplementary characters.
- [x] Check response serialization, stored rows, mixed batches and mutation coverage.

Six malformed Unicode cases failed before validation. All 69 history tests passed after the fix, and mutation testing killed all 36 sync mutants. Live Unicode replay passed in the 114-test image suite.

### SQLite parameter limits

- [x] Reproduce failure when distinct incoming hashes exceed the connection's
  SQL variable limit, including replay of a previously successful batch.
- [x] Bound each lookup by the actual SQLite connection limit, keeping the
  transaction, duplicate checks and per-row errors intact.
- [x] Verify at-limit, over-limit and multi-batch sync, mutation and live API.

With a 32-variable connection limit the original handler returned 503 on
33 and 97 distinct hashes and on replay of 32 with one new hash. Group
the distinct lookup values with itertools.batched using the connection's
SQLITE_LIMIT_VARIABLE_NUMBER. Keep the single transaction and recheck
for concurrent inserts. A detached driver or a zero bind limit follows
the existing storage-unavailable path. All 74 history cases passed,
including malformed rows, concurrency, rollback and multiple groups.
All 44 history sync mutants were killed.

At 42d1dd84 a disposable Testcontainers run started Uvicorn on loopback
with external networking off and development authentication disabled.
A SQLAlchemy connection listener set the variable limit to 32 on both
SQLite connections. For each of 32, 33 and 97 distinct hashes, the first
request saved all rows. A mixed replay saved one new row, skipped the
original rows and one extra duplicate, and rejected one malformed row.
Replaying all valid rows saved nothing. All nine requests returned 200
with the expected counts. The Pillow audit still blocks the full check.
