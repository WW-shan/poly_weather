# Stage E — Target-Price Passive Quote Replay

- **Date:** 2026-11-04
- **Status:** exploratory execution counterfactual; not preregistered, not
  promotable.
- **Verdict:** **REJECTED** on the primary sample; the later-date extension is
  **DATA_BLOCKED** by fill count; the 100% print-capture upper bound is also
  **REJECTED**.
- **Production:** **NO-GO**.
- **Primary artifact:** `stage_e_target_price_quote_2026-10-14_21/`
- **Upper-bound artifact:** `stage_e_target_price_quote_upper_bound_2026-10-14_21/`
- **Extension artifact:** `stage_e_target_price_quote_2026-10-22_24/`
- **Reproducer:** `scripts/target_fill_copy_backtest.py --maker
  --quote-at-target-price`
- **Tests:** `scripts/test_target_fill_copy_backtest.py`

## 1. Question

Stage D's maker copy placed a passive bid at the current best bid after a
delay. That is not the target's price. The target's own fills are mostly at or
inside the touch. Stage E asks one controlled question:

> After observing a target BUY fill at price `p`, if we place a passive quote
> at `p` after 30 seconds, does the public print stream still fill us at a
> price that reproduces the target's economics?

This is not a new merge strategy. The target's observed fill price is the
exogenous signal. MERGE and CONVERSION remain inventory-control operations,
not the thesis.

## 2. Protocol

- sample: 2026-10-14..21, 431 inventory-complete events;
- 59,342 target BUY requests;
- 38,163 requests have a causal book at `t+30s` (64.3%);
- quote price: the target's observed fill price;
- quote timing: `t+30s`;
- quote validity: reject a quote at or through the current same-side ask;
- resting window: 300 seconds;
- fill source: direct SELL prints and complement BUY prints;
- queue/fill haircut: 25% of each public print, allocated once across all
  competing resting orders;
- inventory rules: Stage C MERGE/CONVERSION rules;
- fees: zero base;
- unresolved positions: zero payout in `net_worst`, maximum residual payout in
  `net_best`;
- settlement: strict local outcomes.

All 59,342 requests had a valid observed target price, so quote eligibility
did not reduce the sample.

## 3. Results

### 3.1 Primary sample, 25% print capture

| metric | value |
|---|---:|
| events with fills | 390 / 431 |
| filled requests | 6,559 / 59,342 |
| maker fill events | 9,419 |
| fill rate given causal book | 17.2% |
| BUY cost | $11,055.54 |
| BUY shares | 23,207.19 |
| MERGE / BUY shares | 21.7% |
| net worst | **-$799.30** |
| unit edge | **-3.44c/share** |
| event bootstrap 95% net | **[-$2.94, -$0.86]** |

Target-price quoting improves the unfiltered best-bid maker result
(`-$1,101.97`) but remains decisively negative.

### 3.2 Capacity upper bound, 100% print capture

This is an intentionally implausible diagnostic: every eligible public print
is assumed to be fully available to us. It is not a strategy variant.

| metric | value |
|---|---:|
| filled requests | 7,891 / 59,342 |
| maker fill events | 8,499 |
| BUY cost | $17,239.49 |
| BUY shares | 35,781.43 |
| net worst | **-$869.14** |
| unit edge | **-2.43c/share** |
| event bootstrap 95% net | **[-$3.37, -$0.68]** |

Even under this upper bound, the target-price quote replay is negative. The
remaining problem is therefore not merely a conservative queue haircut.

### 3.3 Temporal extension, 2026-10-22..24

- 72 events;
- 849 filled requests;
- 1,245 maker fill events;
- BUY cost $1,374.93;
- net **-$50.40**;
- unit edge **-1.64c/share**;
- event CI95 **[-$2.73, +$1.21]**;
- verdict **DATA_BLOCKED** because fills are below the 1,000-fill gate.

The extension is directionally consistent with the primary result but is
underpowered and not a pristine holdout.

## 4. Comparison

| protocol | fills | net worst | unit edge | event CI95 |
|---|---:|---:|---:|---:|
| Stage D taker, no slippage filter | 37,050 | **-$5,796.97** | -3.16c | [-$15.77, -$10.88] |
| Stage D maker at best bid, 25% capture | 6,978 | **-$1,101.97** | -4.47c | [-$3.72, -$1.52] |
| Stage E maker at target price, 25% capture | 6,559 | **-$799.30** | -3.44c | [-$2.94, -$0.86] |
| Stage E maker at target price, 100% capture | 7,891 | **-$869.14** | -2.43c | [-$3.37, -$0.68] |
| target exact activity P&L | 306,610 BUY shares | **+$1,449.98** | +0.47c | n/a |

Target-price quoting closes part of the execution gap, but not the sign. The
remaining gap is consistent with selection, queue priority, cancel/replace,
and adverse selection, none of which is observable in public prints.

## 5. Interpretation

### Supported

1. The target's observed fill price is a better passive quote anchor than the
   current best bid in this sample.
2. The 25% shared-print-capacity model is not the sole reason the copy loses.
3. The target's public BUY stream plus Stage C inventory rules is still not a
   profitable strategy after realistic delay and public-print fills.

### Not supported

- no claim that target-price quoting is a durable edge;
- no claim that MERGE or CONVERSION creates the missing return;
- no claim that a 100% print-capture model is executable;
- no claim that the target's queue position is replicable;
- no authorization for paper or live trading.

## 6. Decision

**Reject Stage E.** Do not tune delay, haircut, quote price, fee, size, or date
on this sample. Do not add a two-sided quote variant merely because it creates
more fills; that would change the experiment after seeing the result.

## 7. Next valid work

1. Obtain order-lifecycle or account-confirmed queue data.
2. Build a queue-position/fill-probability model only if submissions, cancels,
   replaces, and account fills are observable.
3. If such data become available, preregister a new execution experiment on a
   non-overlapping sample.
4. Until then, the target-replication program remains behaviorally informative
   but economically **DATA_BLOCKED**.

Stage F later tested the two-sided static quote implication of the fill-outcome
model and was also rejected; see `STAGE_F_RESULT.md`. No public-print-only
variant has produced a promotable result.

## 8. Reproduce

Primary:

```bash
python3 scripts/target_fill_copy_backtest.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --prints data/tape/gt.jsonl --prints data/tape/trades.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_e_target_price_quote_2026-10-14_21 \
  --delay-seconds 30 --maker --fill-fraction 0.25 --max-wait 300 \
  --quote-at-target-price
```

Upper bound:

```bash
python3 scripts/target_fill_copy_backtest.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --prints data/tape/gt.jsonl --prints data/tape/trades.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_e_target_price_quote_upper_bound_2026-10-14_21 \
  --delay-seconds 30 --maker --fill-fraction 1.0 --max-wait 300 \
  --quote-at-target-price
```
