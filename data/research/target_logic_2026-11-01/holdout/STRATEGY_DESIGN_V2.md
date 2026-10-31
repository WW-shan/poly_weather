# Holdout Validation Design v2: Top-Edge Pair Assembly

- **Status:** frozen before post-study holdout P&L is computed.
- **Research only:** production decision remains **NO-GO**.
- **Candidate origin:** post-hoc split of the 41-event pilot, not a preregistered discovery.
- **Revision reason:** the original 10/16–10/22 plan was audited before P&L and found to overlap the 392-event lifecycle sample and the 515-event research panel. It is therefore demoted to a replication sample. The primary post-study holdout is now **2026-10-25**.

## 1. Samples

### 1.1 Primary post-study holdout

- **date:** 2026-10-25 only;
- **event family:** highest-temperature events;
- **catalog:** `post_study_events_2026-10-25.json`, built from `data/tape/universe_hist.jsonl`;
- **events:** 49;
- **coverage-feasible events:** 30 at the frozen decision rule;
- **outcome coverage:** 30/30 selected top-edge conditions have definite settlement;
- **overlap:** zero with the 41-event pilot dates, the 392-event lifecycle sample, and the 515-event research panel.

This is a single-date post-study sample. It can reject the candidate or support a forward paper study, but it cannot establish multi-regime stability.

### 1.2 Replication sample

- **dates:** 2026-10-16 through 2026-10-22;
- **event family:** highest-temperature events;
- **catalog:** `weather_event_members_1014_1022.json`;
- **coverage-feasible events:** 149;
- **status:** pilot-disjoint but **research-overlapping**; it is not an independent confirmation.

## 2. Frozen decision rule

At exactly **30 hours before event end**:

1. Sort markets by integer `idx`.
2. Require at least **70%** of the ladder to have a fresh numeric book (`book_ts <= decision_ts`, age <= 3600s).
3. Require all 5 selected buckets to have valid YES bid/ask and finite mids.
4. Rank every contiguous 5-bucket window by the sum of YES mids.
5. Select the highest sum; ties go to the lexicographically smaller start index.
6. Never use the eventual winner, future books, target activity, or target inventory.

## 3. Frozen variants

Primary candidate:

> **top_edge** — quote only the final bucket (position 4) of the selected contiguous 5-bucket range.

Controls/diagnostics, fixed before P&L:

| variant | positions | role |
|---|---|---|
| `full5` | 0,1,2,3,4 | original pilot control |
| `edges` | 0,4 | lower-concentration edge control |
| `middle3` | 1,2,3 | interior control |
| `bottom_edge` | 0 | opposite-edge diagnostic |
| `top_edge_no_carry` | 4 | standalone NO carry diagnostic |

No other subsets, dates, cities, price bands, or thresholds are allowed.

## 4. Quote and inventory state machine

For each selected condition:

- quote YES and NO passively at **best bid + 1 tick**;
- size: **5 shares per side per condition**;
- quote only while time to resolution is between **24 and 48 hours**;
- first fill may be either side;
- opposite side may fill only if `existing_side_average_cost + opposite_quote_price <= 1.00 - 0.01`;
- merge matched shares immediately;
- hold unmatched residual to settlement;
- no sell-after-entry;
- no weather-model fair-value veto;
- no conversion model;
- no leverage.

Caps:

| cap | value |
|---|---:|
| event open cost | $20 |
| total open cost per date | $500 |
| max quotes | 200 |
| fee stress | 0.5c and 1c per share per leg |
| fill stress | 50% of print size |

If the unscaled per-date peak open cost exceeds $500, apply one deterministic uniform size scale `min(1, 500 / peak_open_cost)` to that date. The scale is based only on exposure, never P&L. Report both unscaled and scaled results.

## 5. Primary hypothesis

> On the post-study 2026-10-25 highest-temperature sample, top-edge pair assembly has positive net settlement P&L after residual losses, is not explained by one or two events, and remains non-negative under a 0.5c fee and a 50% print-fill stress.

This is one primary hypothesis. The other variants are controls.

## 6. Required metrics

- eligible events and book coverage;
- fills, buy shares, and buy cost;
- pair completion and merge / buy shares;
- pair cost median and share <= 1;
- pair lock, residual P&L, fees, unresolved cost, and net P&L;
- unit edge in cents per bought share;
- event-level bootstrap 95% CI (10,000 draws, seed 42);
- top-1 and top-5 event share of net P&L;
- date split and leave-one-date-out net range where applicable;
- peak open cost and capacity scale;
- count of prints rejected by pair cap and event cap;
- arrival coverage: prints with a fresh prior book.

## 7. Primary pass / fail rule

The primary candidate is **SUPPORTED FOR FORWARD PAPER ONLY** only if all of the following hold:

1. at least **30 eligible events** and at least **100 fills**;
2. unresolved cost is **$0**;
3. base net P&L > **0**;
4. event-bootstrap 95% CI lower bound > **0**;
5. top-5 event share of net P&L < **50%**;
6. 0.5c fee stress net P&L > **0**;
7. 50% print-fill stress net P&L > **0**;
8. capacity-adjusted peak open cost <= **$500**.

If the base result is positive but any robustness condition fails, the verdict is **INCONCLUSIVE**, not supported.

If base net P&L <= 0, the candidate is **REJECTED** for this sample.

If coverage, settlement, or data integrity fails, the verdict is **INCONCLUSIVE / DATA-BLOCKED**.

The replication sample is evaluated with the same metrics, but its date-stability rule is diagnostic and cannot promote the candidate.

## 8. Conversion blocker

The target uses conversion in 388/392 lifecycle events. This holdout does **not** model conversion because the required `indexSet` values are not available in the local cache, and live network/RPC access failed during this run.

A conversion-aware backtest is forbidden until:

1. the conversion transaction inputs are decoded;
2. `indexSet` bits are mapped to event bucket labels;
3. true cash and YES/NO inventory transitions are reconciled;
4. conversion is treated as value-neutral inventory reshaping, not as free P&L.

API `usdcSize` is not a substitute for decoded conversion cash when `popcount(indexSet) > 2`.

## 9. Search and evidence boundary

The prior literature review covers prediction-market market making, inventory risk, executable complete-set arbitrage, adverse selection, queue/fill probability, and weather-market favorite-longshot bias. A fresh live search was attempted on 2026-11-01, but DNS/RPC access failed. This holdout uses the archived 17-source review as the external evidence base and does not claim new live search results.

## 10. What this holdout cannot prove

- It cannot prove live profitability.
- It cannot prove queue-accurate fill rates.
- It cannot prove conversion-aware target replication.
- It cannot prove a weather-forecast edge.
- It cannot promote the strategy to production.

A supported result only earns a larger forward paper study with account-confirmed fills.
