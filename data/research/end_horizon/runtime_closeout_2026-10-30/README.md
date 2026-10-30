# Runtime closeout 2026-10-30

Read-only evidence for the final paper/shadow runtime pass. No live-money
orders were placed and no historical fills were backfilled.

## 2026-10-30 11:4x CST update

- A second legal-empty-book incident was found on the **main weather feed**:
  a 2,648/2,652 token snapshot failed because four tokens returned valid
  empty books `{}`. The main feed had been using `allow_empty=False`.
- Fix: `recorder.snap_main_books()` now uses the same individually verified
  empty-token path as the extra feed, writes tombstones to
  `data/tape/books_empty.jsonl`, and still fails closed on API errors,
  foreign tokens or non-object responses. Regression:
  `test_snap_main_books_accepts_confirmed_empty_weather_tokens`.
- Controlled restart: old recorder PID 87151 stopped with SIGINT; watchdog
  started recorder PID **97117**. Watchdog remains PID **90073**.
- The 11:13:49 CST snapshot recovered **903 normal + 423 tombstone = 1,326
  conditions**. `verdict_preflight.py` returned READY; `fill_audit --window
  7200` remained `flagged: none`.
- Terminal h12 gate registry is now **27 FAIL / 0 PASS**. The 26th failure is
  `shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095`: 439 fills,
  -4.52c, realized -$523.85, eq_mkt -$839.47, coverage 92.7%,
  `FAIL:realeqcovunit`. The 27th is
  `shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095`: 877 fills,
  -4.59c, realized -$574.49, eq_mkt -$662.91, coverage 99.0%,
  `FAIL:realequnit`.
- Deep-cause evidence is in
  `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md`.
  Strict arrival proof collapses the q8590 historical edge from +8.33c to
  +0.97c; the historical positive was driven by realised outcomes beating the
  weather model, not by entry prices below model fair value.
- The three target-profile gates remain pending:
  b250 2026-11-01 23:26:42 CST, lowonly 2026-11-03 00:09:56 CST,
  cap1000 2026-11-03 01:41:30 CST.
- Final verification: `pytest -q` **1182 passed**; compileall,
  `bash -n deploy/preflight.sh`, `git diff --check` and evidence SHA sums
  pass. `fill_audit --window 7200` reports `flagged: none`.
- Non-sandbox `verdict_preflight.py`: **READY**. Non-sandbox
  `final_audit.py --symmetric-only`: **NOT READY, only 1 failing item:
  120h forward gate not passed**. The earlier sandbox-run fill-coverage
  boundary failure did not reproduce; the non-sandbox fill audit covered
  15 arms with `uncovered=0`, and B replay checked 353 fills with 0
  violations.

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
