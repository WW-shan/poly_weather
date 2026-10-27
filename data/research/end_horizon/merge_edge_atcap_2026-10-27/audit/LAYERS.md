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

Status: **81/81 payloads, 0 errors** for the original at-cap/dose evidence,
plus **12/12** low90 2x, **6/6** low90 4x, **4/4** q-at-cap pilot, and
**1/1** pair-init pilot.  The current total is **104/104, 0 errors**:

- `audit_all.json`: 57 (baseline + at-cap + 4x + 1K + s300 + robustness + pilot);
- `audit_s150.json`: 12 (s150 baseline/at-cap);
- `audit_cap1000_q4.json`: 12 ($1K baseline/at-cap at 4x FIFO);
- `audit_low90.json`: 12 (low90 baseline/at-cap at 2x);
- `audit_low90_4x.json`: 6 (low90 at-cap at 4x);
- `audit_q_pilots.json`: 4 (q-at-cap and 0c-control pilots).
- `audit_pairinit.json`: 1 (cheap-YES pair-init smoke on b15).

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

## L9. Low90 expansion audit (rejected)

The low90 extension was run as a separate single-variable test:

- low band max leg changed from 0.85 to 0.90;
- baseline and at-cap 3c variants both run on the clean-six windows;
- 2x and 4x FIFO stresses run;
- same frozen tape, final settlement cutoff, half-open windows, and paper
  arrival filter as the primary evidence.

All 18 low90 payloads pass the independent audit.  The economic result is
negative for the extension: low90 at-cap has 18,704.93 low-NO shares versus
9,288.14 for low85 at-cap, but only 1,253.98 merged shares versus 926.60.
Unit edge falls from 7.063c to 5.517c at 2x and from 7.835c to 6.491c at 4x.
The b20 window is -$69.93 at 2x and -$120.57 at 4x, versus +$387.78 and
+$178.04 for low85 at-cap.  The tail is concentrated in Miami (-$272.01) and
Karachi (-$263.88).

Status: **REJECTED as a candidate; audited as negative evidence**.

## L10. Merge intensity is not a risk-free substitute for edge

A pair completed at total cost `c < 1` has locked payoff `1 - c` and does not
depend on the outcome probability.  That does not make the whole strategy
outcome-independent:

- the first leg is naked until completion and still has winner probability;
- the completion may never arrive, leaving residual inventory;
- paying a higher price for completion reduces or can eliminate `1 - c`;
- forced completion volume consumes shared inventory and can crowd out
  better edge.

The target's clean-six has 24.37% merged/buy but residual -$61.70.  Our
low85 at-cap is still settlement-dominant (merge P&L only 2.78% of total).
Prior high-merge experiments reached 18% merged/buy but earned +$1,352 /
3.03c / 5-of-7, below the low-merge baseline +$1,569 / 3.97c / 6-of-7; pure
pair-only was also worse.  Increasing merge ratio without improving residual
selection and completion cost is therefore not a valid risk-reduction claim.

## L11. YES-sleeve and more-merge controls (2026-10-28)

All new payloads were run from the same frozen tape/resolution and audited
independently.  The yes24 payloads were regenerated because the first run
omitted the YES sleeve from `effective_config` and used the live-growing
`data/weather/pyes_ledger.jsonl` rather than the frozen copy.  The replay
results were unchanged, but provenance is now complete:

- frozen inputs: **12/12 SHA-256/bytes OK**;
- `audit/audit_yes24.json`: 12/12 OK;
- `audit/audit_merge_variants.json`: 23/23 OK;
- cumulative merge-evidence audit: **139/139, 0 errors**;
- full regression: **638 passed**.

Economic controls:

| clean-six, 2x | total | merge P&L | merged | edge | maxDD |
|---|---:|---:|---:|---:|---:|
| low85 at-cap 3c | +$1,359.66 | +$37.74 | 926.60 | 7.063c | $1,128.10 |
| yes24 0.10-0.20 | +$1,414.87 | +$41.18 | 979.88 | 7.250c | $1,003.36 |
| narrow yes + at-cap 2c | +$1,420.70 | +$42.38 | 1,035.13 | 7.242c | $1,003.36 |
| broad yes 0.10-0.50 + at-cap 2c | +$1,386.61 | +$62.77 | 1,440.03 | 6.438c | $945.41 |

4x: yes24 +$1,061.17 / merge +$24.47 / maxDD $689.02; broad +$1,055.39 /
merge +$37.62 / maxDD $653.48.  The broad variant lowers maxDD but increases
unpaired YES from 409 to 1,272 shares and same-cycle stale naked NO from
about 3.4 to about 334 shares.  Its b15 gain comes from 0.30-0.50 residual
YES wins, not pair lock.  Narrow at-cap adds only +$5.83 and +$1.20 merge.

Status: **broad = risk-first research only; narrow = tiny weak improvement;
main candidate unchanged**.

## L12. External cross-check

The decision was checked against Polymarket's official *Manage Positions*,
*Market Making*, *Negative Risk Markets*, and *Fees* documentation, plus:

- arXiv:2607.17991 (optimal prediction-market market making with terminal
  settlement/inventory risk);
- arXiv:2608.00666 (executable vs payoff-only arbitrage; conversion/capital
  lock-up);
- arXiv:2610.13593 (time-varying favorite-longshot bias in Polymarket weather);
- arXiv:2610.26789 (thin-book Polymarket market-making adverse selection);
- arXiv:2609.12878 (favorite-longshot bias and grouping effects).

These sources agree that merge is inventory conversion, not an independent
return stream, and that inventory/tail control is the relevant risk lever.
