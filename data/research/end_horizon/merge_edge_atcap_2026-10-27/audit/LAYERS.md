# Layer-by-layer audit

This file records the checks run for the 2026-10-27 merge/edge at-cap
evidence.  Each layer is independently evidenced; a later layer does not
implicitly trust an earlier one.

## L0. Scope and clock

- Windows: `b15,b16,b18,b19,b20,b21`; each is half-open
  `[12:00:00Z, next 12:00:00Z)`.
- Activity files are named by END date: `2026-10-17_24h.jsonl` belongs to
  b16 and its `10-17T12:00Z` boundary row is excluded from b16.
- Final settlement cutoff: `2026-10-26T20:42:00Z`.
- replay cycle 30s, book age 300s, causal cycle-clock mid history.

Status: **PASS** (`target/target_clean6.json`, `target/target_8w.json`).

## L1. Frozen input identity

`frozen_hashes.txt` compares every frozen tape file and the final resolution
sidecar to its manifest SHA-256 and byte count.

- tape: `books.jsonl`, `gt.jsonl`, `trades.jsonl`, `universe.json`,
  `universe_hist.jsonl`, `universe_old.json`, `pyes_ledger.jsonl`,
  `settled_cache.json`, `resolution_times.json`, `allow_5954.json`;
- final resolution: `resolution_times.json`, `settled_cache.json`.

Status: **12/12 OK**.

## L2. Raw structure and boundaries

`frozen_structural.json` and `frozen_structural.log` check:

- books: 5,237,648 rows, 8,618 conditions, 0 duplicate `(cond, ts)`,
  0 crossed, 0 out-of-order, 0 invalid/missing price, 0 negative size;
- gt: 662,480 rows, 0 duplicate full key, 0 invalid fields;
- trades: 115,393 rows, 0 duplicate full key, 0 invalid fields;
- universe history: 1,012 snapshots, 1,315,330 rows, 0 duplicate condition
  within a snapshot;
- p_yes: 5,278,051 rows, 0 invalid p;
- activity: 79,801 rows, 0 bad rows, 1 cross-file boundary duplicate.

Status: **PASS**, with the known non-census tape gaps documented in the
evidence README.

## L3. Replay input causality

`audit_replay.py` independently rebuilds the fill ledger from the JSON
payloads and checks:

- fill timestamp inside the replay window and active quote interval;
- tick used for the quote versus the causal universe-history tick;
- fresh quote book at the fill, quote age, queue-ahead consumption;
- print provenance and late-print filtering;
- merge/settlement accounting and final settlement cutoff;
- event-cap reservation and fill-size constraints.

The audit does not call the replay accounting functions.

Status: **81/81 payloads, 0 errors**:

- `audit_all.json`: 57 (baseline + at-cap + 4x + 1K + s300 + robustness + pilot);
- `audit_s150.json`: 12 (s150 baseline/at-cap);
- `audit_cap1000_q4.json`: 12 ($1K baseline/at-cap at 4x FIFO).

## L4. Quote-engine invariants

The tested at-cap branch in `quote_engine.py`:

- only lifts a *completion* leg when the opposite leg is already held;
- caps at `1 - pair_edge - held_avg` and at `ask - tick`;
- remains a post-only maker BUY and never crosses the ask;
- sizes the completion to the unmatched inventory, not the full sleeve;
- keeps the ordinary NO quote engine active (pure pair-only tested worse).

Regression coverage: `scripts/test_fav_improve.py`,
`scripts/test_combined_shadow.py`, `scripts/test_combined_live_preview.py`,
`scripts/test_live_combined.py`.

Status: **PASS**; full suite 635 passed.

## L5. Paper state/configuration

New state:
`data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095`.

- v2 fingerprint: `low_pair_at_cap=true`, `low_pair_min_edge=0.03`,
  `queue_mult=2.0`, full q/low/yes/combined sleeve snapshots;
- first nonzero quote: `2026-10-27T15:26:42Z`;
- no fills yet (checked snapshot: cycle 74).

Status: **PASS for config; fill evidence PENDING**.

## L6. Preview/live config parity

`parity/b250_atcap3c_quote_plan.json` and
`parity/paper_live_parity_2026-10-27T1540Z.json`:

- quote-plan row parity: exact, 0 missing/extra;
- kept parity: exact, 0 missing/extra;
- observed live checks reached 6/6 rows; the 15:40 archived snapshot is 4/4;
- `paper_config_ok=true`;
- budget and shared event caps OK;
- fill audit: 0 violations (0 fills, so fill-level parity remains open).

Status: **PASS for quote-plan; fill-level parity PENDING**.

## L7. Forward gate

`parity/live_gate_2026-10-27T1526Z.json`:

- frozen profile: OK;
- paper config: OK;
- forward 120h gate: not passed;
- project conclusion: not ready.

The arm is registered in `data/forward_h12/start.json` and
`first_quotes.json`; 72h decision point `2026-10-30T15:26:42Z`, 120h due
`2026-11-01T15:26:42Z`.

Status: **PENDING (expected; not a failure)**.

## L8. Remaining risks

- No live fills; fill-level paper/live parity cannot be claimed.
- Live capture union was 71% in the latest 20-minute sample; not a full
  market census.
- Target activity P&L is an activity-window approximation, not a full wallet
  equity curve.
- Six windows overlap in market dates; the paired CI is descriptive.
- $1K 4x result is weak (4/6, CI crosses zero); at-cap is not a guaranteed
  capacity effect.
- No real-money GO until forward gates, settlement coverage, and fill-level
  parity pass.
