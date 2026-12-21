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
