# Match history exports to cursor order

Feature 5.3 needs stable archive results when multiple predictions share a timestamp.

- [x] Reproduce mismatched model-filtered JSON and CSV exports.
- [x] Reuse the paginated list order in the export query.
- [x] Compare exports with live pages and verify changed code and full checks.

Use SQLite for exact timestamp ties, newer records and excluded models.
Stress page boundaries in the container and compare the parsed downloads.
Check the sort keys with mutation testing. Keep the API shape and visibility policy unchanged.

- [x] Reproduce cursor repetition and inclusive filter loss with SQLite defaults.
- [x] Reproduce the scan caused by normalizing timestamps on the first page.
- [x] Index the normalized timestamp and ID without rewriting existing rows.
- [x] Verify the migration on empty and previous databases, including rollback.

The first normalized query took 73 ms for 100 of 100,000 rows versus 0.47 ms
for the raw timestamp index. A SQLite VM instruction budget now detects
unbounded sorts without relying on elapsed time.

## Verification

| Category | Result |
| --- | --- |
| Unit | Passed model filters, timestamp ties, inclusive bounds and second versus microsecond precision |
| Integration | Passed packaged SQLite migrations from empty and c71a6be0aa56 through downgrade and re-upgrade |
| Positive | Both export formats matched the two pages, including each prediction exactly once |
| Negative | Reproduced and fixed repeated cursor rows and omitted boundary rows |
| Stress | Passed the SQLite instruction budget and a separate 100,000-row archive measurement |
| Load | Passed 400 exports across 20 clients with zero errors and p95 below two seconds |
| Chaos | Inapplicable to a local query and additive index with no new dependency or recovery path |
| Mutation | Killed all 36 ordering mutants without timeouts |

The indexed first page took 0.51 ms median in ten in-memory runs. The last
100 rows via cursor took 6.50 ms. These are local measurements. Migration
abf6391d4507 adds an index without rewriting rows. Allow space for the index
and time to build it when upgrading a large archive.

The full check passed 2,205 tests at 96.74% coverage. The repository mutation
gate passed with 21 API and 14 model timeouts outside the ordering module.

## Combined archive verification on 6128425b

Integrated 74c86926 and ea5b4734 without changing archive visibility.
Both live scenarios passed on image 423521ea9892, including 400 filtered
exports, 400 repeat imports and migration from empty and prior schemas.
All 28 live and 111 focused unit tests passed. Mutation testing killed 36
ordering and 19 sync mutants. The API compatibility and SDK checks passed.
The combined make check stopped at Pillow CVE-2026-137940. The earlier full
suite results above apply to the individual branches.

## Dashboard integration on 15a1abf6

- [x] Reproduce empty exports for exact bounds east and west of UTC.
- [x] Share the UTC conversion with imports. Reject unrepresentable bounds with 422.
- [x] Check the original browser timestamps through CSV and JSON exports.
- [x] Verify migrations, filters and concurrent export ordering in the final image.
- [ ] Pass the full check after the Pillow audit clears.

Image 0368df5757fb passed all 32 live cases. The migration covered both
empty and prior schemas. All 400 exports matched the paginated IDs and
met the existing p95 limit. See the [combined verification](../history-sync/plan.md#dashboard-integration-on-15a1abf6)
for failure recovery, load and mutation results.
