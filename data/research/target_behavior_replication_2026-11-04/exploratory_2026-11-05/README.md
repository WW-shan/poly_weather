# Exploratory Maker Screens — 2026-11-05

These are one-off exploratory screens, not production backtests and not
promotion candidates. They are archived because their negative results close
the event-level ladder and target-price pair branches.

## 1. Event-level contiguous top-5 ladder

Script:
`scripts/event_ladder_maker_exploratory.py`

Rule:

- signal: first target BUY in an event;
- quote time: signal + 30s;
- select the best contiguous 5-bucket window by causal YES mid;
- quote both YES and NO at current best bid, 5 shares each;
- FIFO queue-ahead model using displayed best-bid depth;
- 8-hour quote window;
- Stage C MERGE/CONVERSION rules;
- strict settlement.

Results:

| sample | source events | selected events | fills | shares | net | unit | CI95 net | coverage |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| 2026-10-15..21 | 381 | 43 | 453 | 1,950.73 | **-$46.75** | **-2.40c** | [-$2.86, +$0.66] | 100% |
| 2026-10-27..11-03 | 467 | 84 | 746 | 3,120.56 | **-$148.99** | **-4.77c** | [-$3.23, -$0.53] | 74.8% |

Verdict: **REJECTED**. The OOS confidence interval is entirely below zero.
The selected-event count is limited by requiring five valid bucket books at the
signal time, so this is not a claim about every event in the sample.

## 2. Target-price paired maker

Script:
`scripts/target_price_pair_maker_exploratory.py`

Rule:

- signal: target first BUY, observed side and price;
- quote time: signal + 30s;
- quote the target side at the target fill price;
- quote the opposite side at `1 - target_price - 0.01`;
- 25% shared print capture (Stage E/F execution model, not FIFO);
- 8-hour quote window;
- Stage C MERGE/CONVERSION rules;
- strict settlement.

Result on 2026-10-15..21:

| metric | value |
|---|---:|
| first-buy conditions | 2,063 |
| quote requests | 1,260 |
| fills | 912 |
| shares | 4,034.36 |
| net | **-$81.15** |
| unit | **-2.01c/share** |
| CI95 net | [-$0.505, -$0.066] |
| settlement coverage | 100% |
| MERGE / BUY shares | 25.7% |

Verdict: **REJECTED**. The CI is entirely below zero. Per the stop rule, the
later OOS extension was not run after the primary negative result.

## 3. What this closes

- Event-level top-5 maker quoting does not recover the target's edge.
- Target-price two-leg pair quoting does not recover the target's edge.
- The failure is not merely "copy the first leg as a taker"; the target's
  selection, queue priority, and inventory path remain unavailable.

The scripts are archived for audit only. They are not wired into production,
paper, or live execution.
