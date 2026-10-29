# Runtime closeout 2026-10-30

Read-only evidence for the final paper/shadow runtime pass. No live-money
orders were placed and no historical fills were backfilled.

## Book tape and sidecars

- Repeated `book snapshot incomplete: 188/200 tokens returned` was the
  non-weather extra feed, not the weather main tape. The 12 omitted tokens
  returned valid empty `[]` books individually.
- Main feed defaults: `--book-budget 90 --book-workers 8`.
- Extra feed defaults: `--extra-book-budget 60 --extra-book-workers 4`.
- One monotonic snapshot deadline covers initial fetch, missing-token retry,
  and per-token empty verification. Book rows use the conservative snapshot
  start timestamp.
- Main `books.jsonl` remains numeric-only. Empty/unquotable snapshots live in
  `data/tape/books_empty.jsonl`; extra tombstones live in
  `data/tape/nonweather_books_empty.jsonl`.
- `scripts/book_tape.py` is the shared time-ordered reader. All active replay,
  research, mark, coverage and scan consumers are tombstone-aware: a clear
  invalidates older quotes; a later numeric row can restore the condition.

## Transactional commit

Each recorder snapshot now publishes in this order:

1. tombstone sidecar write + flush + `fsync`;
2. normal main-tape write + flush + `fsync`;
3. atomic `data/tape/books_commit.json` receipt.

The receipt records `snapshot_ts`, `committed_at`, `expected_conditions`,
normal/tombstone row counts, and before/after sizes for both streams.
Sidecar or main-tape persistence failure raises `BookCommitError`; the
recorder exits rather than continuing on an ambiguous commit. The watchdog
validates receipt row counts and stream growth, so it no longer depends on
main-tape mtime alone. A no-tombstone snapshot still touches the sidecar
heartbeat.

Latest observed main receipt:

- expected conditions: 1,201;
- normal rows: 903;
- tombstone rows: 298;
- main and sidecar sizes both advanced.

Latest `audit_active_data.py` schema scan:

- main books: 7,272,015 rows, 0 empty, 0 bad, 0 crossed, 0 duplicate;
- main sidecar: 14,376 rows, 0 bad, 0 duplicate;
- extra books: 496,611 rows; extra sidecar: 294 rows;
- no bad JSON, schema error or duplicate condition/ts in any stream.

## Runtime state

- watchdog PID `90073`; recorder PID `91992`.
- 42 watchdog-managed shadows + the independent q25 research arm are alive
  (43 total).
- All 43 have `generation_started`, a valid `books_empty.jsonl` offset and
  heartbeat age below 300s. Latest sampled maximum heartbeat age was 62.3s.
- `fill_audit` uses the generation boundary: fewer than 15 minutes of
  post-restart coverage with zero fills is `WARMUP`; after that the normal
  strict FLAG rule applies.

## Audits

- `python3 scripts/fill_audit.py --window 7200`
  - `window 2.0h; flagged: none`
  - latest clean rerun reports target arms `ok`; one earlier scan hit a
    transient state-update window and was followed by a clean same-window run.
- `python3 scripts/verdict_preflight.py`
  - `READY`: supervision, ledger, book receipt freshness, prereg, markers,
    CLOB, disk all `ok`.
- `python3 scripts/final_audit.py --symmetric-only`
  - PASS: batches, coverage, acceptance, criterion 1, batch deltas,
    verdict rule, prereg hashes, ledger, fills, B fill replay, arms,
    frozen profile, paper config, conclusion, supervision.
  - Only failure: `120h gate has not passed` for `b250_atcap3c`.
  - fills: 15 arms covered, uncovered 0; B replay: 265 fills, 0 violations;
    arms: 51 OK.
- `python3 -m pytest -q`
  - `1181 passed in 90.09s`.
- `python3 -m compileall -q scripts`, `bash -n deploy/preflight.sh`,
  `git diff --check`: pass.

## Forward gates

- b250_atcap3c: due 2026-11-01 23:26:42 CST.
- lowonly_s250_atcap3c: due 2026-11-03 00:09:56 CST.
- cap1000_atcap3c: due 2026-11-03 01:41:30 CST.
- `shadow_low24_48_8085_8095` reached 120h and failed with
  `FAIL:realeqcovunit` (408 fills, -1.77c, coverage 85.3%).
- `shadow_low24_48_8085_h2_8095` reached 120h and failed with
  `FAIL:realeqcovunit` (230 fills, -7.43c, coverage 86.3%, realized
  -$158.93).
- `shadow_low24_48_8085_h2_s30_8095` reached 120h and failed with
  `FAIL:realeqcovunit` (222 fills, -6.48c, coverage 86.8%, realized
  -$238.64).
- `shadow_low24_48_8085_h2_s100_8095` reached 120h and failed with
  `FAIL:realeqcovunit` (228 fills, -11.65c, coverage 88.7%, realized
  -$707.71).
- All fail markers/reports are retained; no low24 arm was promoted.

## Remaining blockers

- The three target-profile 120h gates above have not passed.
- Real live fill parity still has no live fills.
- Task 5 still lacks `PRIVATE_KEY` / `POLY_FUNDER` and explicit human
  authorization.

## Decision

**NO-GO.** Continue paper/shadow. Do not deploy live money, leverage, or
lower the 120h / 30d / coverage / acceptance / maxDD gates. No push.
