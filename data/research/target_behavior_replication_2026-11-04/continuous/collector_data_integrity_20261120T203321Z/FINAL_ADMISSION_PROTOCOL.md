# Final admission protocol — ee9d public L2 session

Frozen before the corrected full-session depth result was available.
This protocol decides whether the public tape can support an exact,
decision-time L2 backtest of the frozen pair strategy. It does not authorize
live trading and does not resolve authenticated own-order lifecycle evidence.

## Frozen identity

- Session: `ee9dd64dfeaa4d1ebbfafad8cf64bdf2`
- Start: `1795558567.799967` / `2026-11-24T22:16:07Z`
- Stop: `1795569360.3717859` / `2026-11-25T01:16:00Z`
- Universe: 476 conditions / 952 tokens
- Universe snapshot SHA-256:
  `a20ddc6a52bc3859ae9317aac6ea4bb27ff5550d89371f626b4c3d0bdfcbc929`
- Session manifest SHA-256:
  `d0f62b46c6ddd8301bb268092613207ade99f7aafeeaa09d85b7054c659f030e`
- Tape SHA-256:
  `6a9531f3e332251e4b5a973bd12f031286f3df2e6365311a4c170c82d3662ab0`
- Tape bytes: `6,426,531,227`
- Evidence root:
  `audits/final_admission_ee9d_20261125T011701Z/`

## Already frozen passes

1. Full-session replay: `REPLAY.json`, schema
   `clob_l2_replay_v1`; one verified/complete/clean session, 952/952 seen and
   ready, zero bad JSON, invalid events, crossed books, pending/dropped deltas,
   cap hits, server-time regressions, superseded deltas, or events after stop;
   exactly five reconciled stale snapshots.
2. Trade coverage: `TRADE_COVERAGE.json`, status `PASS`; exact cycle 22,
   476/476 conditions, 2,851/2,851 realtime rows, 1,467/1,467 canonical taker
   rows, zero missing/pending/duplicate/invalid/unclassified rows.
3. Universe transition: `UNIVERSE_TRANSITION_AUDIT.json`; exact cycle-22 set,
   with the later 19 removed conditions all expired before the cycle-22 window
   ended and zero late rows.

Any later rehash or replacement of these inputs creates a new experiment.

## Corrected depth gate

The corrected builder intentionally omits `--min-received-ts` so startup-spooled
initial books remain in causal order. It keeps only the verified books and
maximum-receive bounds. The earlier bounded build is preserved as
`INVALID_MIN_RECEIVED_*` and `DEPTH_INVALID.json`; it is not admission evidence.

`DEPTH.summary.json` and a full independent row scan must jointly prove:

- schema `poly_weather_l2_depth_tape_summary_v1`, session exactly `ee9d...`;
- `min_received_ts == null`;
- `max_received_ts == 1795569360.3717859`;
- `books_min_ts == 1795558567.799967`;
- `books_max_ts == 1795569360.3717859`;
- summary row count equals the actual nonblank JSONL row count;
- `depth_available > 0`;
- `depth_missing == 0`;
- `in_scope_depth_missing == 0`;
- `in_scope_depth_available == in_scope_nonempty_rows`;
- `in_scope_depth_top_mismatches == 0`;
- `in_scope_depth_coverage == 1.0`;
- out-of-scope source rows are allowed only as explicit exclusions: each must
  have `depth_available=false` and `depth_missing_reason=condition absent from
  universe`; every out-of-scope empty/nonempty row must match the corresponding
  summary counter. No out-of-scope row may contain usable depth;
- `missing_conditions == []` and `l2_unordered_events == 0`;
- every available row has all four level arrays, complete causal provenance,
  finite/nonempty hashes and timestamps, both leg session IDs equal the frozen
  session, and no synthetic depth;
- replay summary has zero bad JSON, invalid events, crossed books, pending and
  dropped deltas/changes, cap hits, server-time or large-server-time
  regressions, superseded deltas, unordered events, and events after stop;
- replay manifest has `coverage_complete=true`,
  `clean_sessions == complete_sessions == verified_sessions == 1`,
  zero incomplete/invalid sessions, zero stop-boundary disagreements and no
  errors;
- last session is closed, manifest/snapshot/universe verified, fresh, complete
  and clean, with 952 seen and 952 ready, zero missing ready tokens, gaps,
  reconnects, anomalies, stale skips, rejected large updates or repair tokens;
- exactly five reconciled stale snapshots, matching the collector stop boundary.

This scoping clarification was frozen before the corrected result: the
authoritative completeness denominator is the 476-condition L2 universe.
Unrelated source-tape rows may be carried as non-usable exclusions, but no such
row may become available depth.

Any failure is preserved and the session is not admitted.

## Frozen strategy and per-fill gate

The pair strategy command is `PAIR_FILL_PREFLIGHT_COMMAND.txt` with exactly one
substitution: `--books-file` points to the corrected `DEPTH.jsonl`; output is
`PAIR_FILL_FINAL.json`. All other strategy parameters, allow-list, universe,
fee-history, trade, GT, settlement, queue and time bounds remain unchanged.

Every retained fill must pass
`research_backtest.per_fill_depth_evidence_violation` and
`research_backtest.per_fill_fee_evidence_violation`, in addition to aggregate
counts. Required: full-L2 source on every fill, no fallback reason, explicit
finite queue-ahead for maker fills, consumed ask levels that exactly reconcile
completion size/price, causal/non-synthetic depth timestamps and hashes, valid
quote age, and an explicit point-in-time taker-only schedule (maker fee zero by
protocol is allowed only with a valid schedule).

## Economics reporting gate

Even after execution evidence passes, report all of: fills, shares, notional,
fees, realized/merge PnL, settled coverage, unresolved cost, stale/nobook mark
cost, event concentration and mark-to-market bounds. A negative or unresolved
economic result is a valid research result and cannot be converted into a
profitability or production claim.

## Final suite gate

`python3 -m pytest -q` must exit 0 with zero failures. Preserve command,
stdout, timing/RSS, exit code and SHA-256. Tests do not substitute for the
independent real-data gates above.

## Verdict vocabulary

- Execution-data admission: `PASS` only if replay, trade coverage, corrected
  depth and every per-fill depth/fee check pass.
- Economic strategy result: reported separately, including negative/null
  outcomes.
- Authenticated own-order lifecycle, exact own queue, partial maker fills,
  cancel/replace and private fee receipts: `DATA_BLOCKED`.
- PnL for the unresolved inventory: `PNL_PENDING`.
- Production: `NO-GO` regardless of this protocol passing.
