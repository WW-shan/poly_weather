# Stage AA — Unfiltered Taker Cheap-YES Copy

- **Date:** 2026-11-05
- **Preregistration:** `STAGE_AA_UNFILTERED_TAKER_CHEAP_YES_PREREG.md`
- **Status:** exploratory late-window positive, subsequently **REJECTED** by
  the independent earlier-window Stage AB replication.
- **Production:** **NO-GO**.
- **Reproducer:** `scripts/target_taker_order_copy_oos.py`
- **Independent audit:** `scripts/audit_target_taker_cheap_yes_ablation.py`
- **Tests:** `scripts/test_target_taker_order_copy_oos.py`,
  `scripts/test_audit_target_taker_cheap_yes_ablation.py`

## Question

Does the target-owned taker YES branch remain economically useful without the
prior-maker freshness filter used by Stage T? The freshness filter was useful
historically but is not cheaply reconstructible at live execution time.

The frozen signal is:

```text
target-owned taker order + BUY + YES + target VWAP < 0.30
```

No freshness, outcome, event, size, or post-result price gate was applied.
The sample is `2026-10-27..2026-11-03 UTC`.

## Result by fixed delay

All runs use the exact-outcome union, target observed shares, first causal book,
ask + 1 tick, 1c adverse-slippage cap, displayed-depth sharing, and select-only
inventory with no MERGE or CONVERSION.

| delay | requests | fills | shares | net worst | unit | coverage | request coverage | CI95 event-mean net | verdict |
|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2s | 3,548 | 705 | 9,555.65 | **+$223.59** | +2.34c | 95.21% | 65.84% | [-$0.178, +$1.439] | **EXPLORATORY_POSITIVE_NOT_PROMOTABLE** |
| **5s primary** | **3,548** | **692** | **9,474.44** | **+$239.18** | **+2.52c** | **95.14%** | **65.87%** | **[-$0.153, +$1.475]** | **EXPLORATORY_POSITIVE_NOT_PROMOTABLE** |
| 30s | 3,548 | 646 | 8,828.02 | **+$215.40** | +2.44c | 96.08% | 65.47% | [-$0.160, +$1.381] | **EXPLORATORY_POSITIVE_NOT_PROMOTABLE** |

The point estimate and unit edge are stable across delays, but every event
bootstrap CI crosses zero. The 5s result depends on 692 fills and is not a
large-sample success.

## Fee stress at 5s

| fee/share | net worst | unit | CI95 event-mean net | verdict |
|---:|---:|---:|---|---|
| 0 | +$239.18 | +2.52c | [-$0.153, +$1.475] | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |
| 0.5c | +$191.81 | +2.02c | [-$0.266, +$1.364] | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |
| 1c | +$144.44 | +1.52c | [-$0.377, +$1.253] | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |

Fee stress reduces the point estimate but does not flip it. It also does not
fix the CI or the data-quality problem below.

> **CI scale correction (2026-11-05):** the earlier Stage AA table
> multiplied the source JSON's event-mean bootstrap values by 1,000. The
> source values are the raw event-mean USD ranges shown above. The sign and
> verdict are unchanged. Stage AC separately reports correctly summed
> total-net event bootstrap intervals.

## Temporal stability

| segment | requests | fills | net | unit | coverage | request coverage | verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| 10/27–10/30 | 1,587 | 361 | +$77.05 | +1.46c | 100.00% | 79.65% | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |
| 10/31–11/03 | 1,961 | 331 | +$162.13 | +3.87c | **89.61%** | 54.72% | **DATA_BLOCKED** |

Both halves have positive point estimates, but the later half is below the
existing 95% settlement-coverage gate. Daily results are not uniform: 10/27
and 10/28 are negative, while later dates are mostly positive. Top-5 positive
events contribute 58.5% of positive net. This is not a stable, diversified
edge.

## Why removing freshness matters

The unfiltered branch contains **3,548** requests, including **1,440** requests
that Stage T's prior-maker freshness filter would have excluded. The source
order filter found 9,613 admitted taker orders, zero non-BUY taker rows, zero
token/condition mismatches, and one unmapped asset row. The
independent audit reconstructs this entire set directly from target orders
without reading settlement outcomes. It also reproduces all three fee cases,
temporal halves, causal books, depth consumption, and fill-level settlement
economics with all checks passing.

For comparison, the fresh cheap-YES control at 5s has 2,108 requests and 427
fills, +$334.38 / +5.87c, CI [$0.021, +$1.8366], but settlement coverage is
only **94.50%**, so it remains `DATA_BLOCKED`. Neither the fresh nor unfiltered
branch is promotable.

## Decision

**No promotion.** The unfiltered taker cheap-YES branch is economically
interesting but statistically weak and has a below-gate later half. The
preregistered earlier-window Stage AB replication is **-$280.89 / -2.69c** at
5s with a fully negative CI and both temporal halves negative. The sign reversal
rejects this branch. Do not add a size, event, price, or concentration gate,
and do not launch a forward observer for it. See `STAGE_AB_RESULT.md`.

Canonical outputs:

- `stage_aa_unfiltered_taker_cheap_yes_delay2_2026-10-27_11-03/`
- `stage_aa_unfiltered_taker_cheap_yes_delay5_2026-10-27_11-03/`
- `stage_aa_unfiltered_taker_cheap_yes_delay30_2026-10-27_11-03/`

Each directory contains `AUDIT_UNFILTERED.json` with `ok: true`.
