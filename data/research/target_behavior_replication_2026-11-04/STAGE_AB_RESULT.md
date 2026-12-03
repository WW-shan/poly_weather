# Stage AB — Earlier-Window Unfiltered Taker Cheap-YES Replication

- **Date:** 2026-11-05
- **Preregistration:** `STAGE_AB_EARLY_UNFILTERED_TAKER_PREREG.md`
- **Status:** preregistered earlier-window replication; **REJECTED**.
- **Production:** **NO-GO**.
- **Order lifecycle:** `stage_ab_order_lifecycle_2026-10-14_10-26/`
- **Reproducer:** `scripts/target_taker_order_copy_oos.py`
- **Independent audit:** `scripts/audit_target_taker_cheap_yes_ablation.py`

## Question

Does the Stage AA unfiltered target-taker cheap-YES result survive in the
independent, non-overlapping earlier window `2026-10-14..2026-10-26`?

The rule, delay, execution, outcome union, and gates were unchanged from the
preregistration. No parameter was re-optimized.

## Chain lifecycle reconstruction

The earlier public-chain order lifecycle was reconstructed before the PnL run:

- activity rows in window: **87,563**;
- block range: `95,487,035..96,235,962`;
- decoded target-related fills: **90,205**;
- target-owned orders: **84,200**;
- target maker / taker / both orders: **68,801 / 15,398 / 1**;
- target taker orders with one fill: **15,398 / 15,398**;
- token/condition mismatches among admitted orders: **0**;
- non-BUY taker rows: **0**;
- 14 order rows lacked a token-leg mapping (11 were taker), leaving
  **15,387 admitted taker orders** for the backtest; the dropped rows are
  counted explicitly and are not silently treated as outcomes.

## Result by fixed delay

| delay | requests | fills | shares | net worst | unit | coverage | request coverage | CI95 event-mean net | verdict |
|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2s | 4,649 | 834 | 10,751.24 | **-$301.58** | -2.81c | 100.00% | 77.26% | [-$0.728, -$0.178] | **REJECTED** |
| **5s primary** | **4,649** | **810** | **10,428.31** | **-$280.89** | **-2.69c** | **100.00%** | **77.24%** | **[-$0.694, -$0.149]** | **REJECTED** |
| 30s | 4,649 | 712 | 9,170.26 | **-$286.75** | -3.13c | 100.00% | 77.39% | [-$0.666, -$0.195] | **REJECTED** |

The negative result is stable across all three delays and the full-sample CI is
negative at every delay. Of the 4,649 selected requests, **1,913** had a prior
target maker order in the same condition within one hour and would have been
removed by Stage T's freshness filter; their inclusion does not rescue the
branch.

## Temporal stability at 5s

The dynamic chronological split is fixed by the sample range:

- first half: `2026-10-14..2026-10-20`;
- second half: `2026-10-21..2026-10-26`.

| segment | fills | net | unit | coverage | verdict |
|---|---:|---:|---:|---:|---|
| 10/14–10/20 | 380 | **-$195.04** | -3.91c | 100.00% | **REJECTED** |
| 10/21–10/26 | 430 | **-$85.86** | -1.58c | 100.00% | **REJECTED** |

Both halves are negative. This is not a sample-boundary or settlement-coverage
artifact.

## Comparison with Stage AA

| non-overlapping window | 5s requests | 5s fills | net worst | unit | CI95 net | verdict |
|---|---:|---:|---:|---:|---|---|
| 10/14–10/26 | 4,649 | 810 | **-$280.89** | -2.69c | [-$0.694, -$0.149] | **REJECTED** |
| 10/27–11/03 | 3,548 | 692 | **+$239.18** | +2.52c | [-$0.153, +$1.475] | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |

The sign reverses across the only two non-overlapping windows. The later
positive point estimate is therefore a regime-specific result, not a stable
target-behavior edge.

## Audit

All three earlier-window delay outputs pass
`AUDIT_UNFILTERED.json` with `ok: true`. The audit independently re-selects the
same 4,649 requests, verifies that every source is a target-owned single-fill
taker BUY mapped to the same YES condition, reconstructs the causal books,
replays all fee cases, and reconciles every fill and settlement outcome.

## Decision

**REJECT the unfiltered taker cheap-YES copy.** Do not tune price, size,
freshness, event date, or concentration on these two windows. Do not launch a
forward paper observer for this branch. The next research question must start
from a different live-observable target behavior or from target inventory
context that can be reconstructed causally before the decision.
