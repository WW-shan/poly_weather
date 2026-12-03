# Stage U Target Action Economics — 2026-11-05

- **Status:** `DIAGNOSTIC_ONLY`; production **NO-GO**.
- **Reproducer:** `scripts/target_action_economics.py`
- **Tests:** `scripts/test_target_action_economics.py`
- **Artifact:** `stage_u_target_action_economics_2026-11-05/`
- **Scope:** historical target-owned orders, exact verified outcomes, actual
  source-order fees. Forward full-order economics is not claimed.

## Question

The earlier cheap-YES taker copy branch was positive historically but not in
the early forward refresh. This audit asks whether the target's broader maker
and taker behavior is a more robust source of edge.

## Data boundary

- raw target order rows: **44,560**
- admitted target orders: **44,559**
- dropped no-asset-leg rows: **1**
- conditions: **2,589**
- resolved conditions: **2,315**
- order coverage: **94.10%**
- event-level bootstrap is used; unresolved orders are zero payout in
  net-worst and full payout in net-best.

## Broad action economics

| branch | orders | shares | net worst | unit worst | net best | event CI worst | leave-top5 worst |
|---|---:|---:|---:|---:|---:|---|---:|
| `maker/no` | 19,478 | 91,307.89 | **-$3,872.18** | -4.24c | +$1,773.35 | [-$10.19, -$4.43] | -$4,326.32 |
| `maker/yes` | 15,468 | 70,188.96 | **-$963.92** | -1.37c | +$2,675.71 | [-$3.53, -$0.07] | -$1,380.03 |
| `taker/no` | 5,022 | 35,645.43 | **-$1,601.87** | -4.49c | +$695.92 | [-$5.87, -$1.24] | -$1,778.25 |
| `taker/yes` | 4,591 | 56,796.83 | **-$131.36** | -0.23c | +$3,328.39 | [-$2.21, +$1.87] | -$875.04 |

Overall target-order net-worst is **-$6,569.33** and net-best is
**+$8,473.37**. The unresolved tail remains large.

## Price-bin check

There are small positive net-worst cells in low-priced maker/YES and
taker/YES bins, but they are tail-concentrated: their event CIs cross zero and
their leave-top5 values are negative. The broad role/leg aggregates are
negative. These cells are descriptive, not gates.

## Interpretation

1. Broad target market making is not a demonstrated positive branch.
2. Broad target taker behavior is not positive either; taker/YES is only
   slightly negative and taker/NO is materially negative.
3. The historically positive result remains the narrow Stage-T fresh
   cheap-YES taker subset, not the target's broad order flow.
4. This audit does not establish a new executable strategy and does not
   justify adding filters.
5. Forward full-order economics must wait for a complete verified outcome
   map; the current forward verified map covers only the frozen selected
   subset.

Production remains **NO-GO / no real money / no leverage**.
