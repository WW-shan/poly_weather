# Handoff — collector integrity

- Mission: `collector_data_integrity_20261120T203321Z`
- Status: **RUNNING — clean candidate stopped, final audits running**
- Production: **NO-GO**
- Data state: **PUBLIC_VALIDATED_EXECUTION_DATA_INCOMPLETE**

## Candidate result

- Session `ee9dd64dfeaa4d1ebbfafad8cf64bdf2` stopped naturally at
  `2026-11-25T01:16:00Z` (`received_ts=1795569360.3717859`).
- `session_complete=true`, `session_clean=true`, 952/952 ready, zero
  gaps/reconnects/errors, zero server-time/large-regression/stale/stale-skip/
  superseded/rejected-large/repair/buffer-drop counters.
- Five `reconciled_stale_snapshots` remain audit-only and require exact replay
  proof. Fee schedules are complete; universe is fresh.
- Tape: 6,426,531,227 bytes, SHA-256
  `6a9531f3e332251e4b5a973bd12f031286f3df2e6365311a4c170c82d3662ab0`.
- Final trade coverage: **PASS** on exact cycle 22, 476 conditions,
  2,851/2,851 realtime and 1,467/1,467 taker rows; zero missing/pending/
  duplicate/invalid/unclassified.
- Universe transition audit: exact cycle-22 set equals the L2 snapshot; all 19
  later-dropped conditions expired at `2026-11-24T12:00:00Z` and have zero rows
  after the cycle-22 window end.

## Running final audits

- Evidence root:
  `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/`
- Manifest-bound full-session replay: **PASS** (`REPLAY.json`)
- Full scoped-depth build: **RUNNING**
- Per-fill depth/fee gate: **PENDING**
- Admission verdict: **PENDING — depth and per-fill gates**

## Boundary

Authenticated own-order lifecycle, exact own queue position, partial maker
fills, cancels/replaces and private fee receipts remain **DATA_BLOCKED**.
PnL remains **PNL_PENDING**. Production remains **NO-GO**.
