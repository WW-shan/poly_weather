# Stage D — Target-Fill Copy Execution Pilot

- **Date:** 2026-11-04
- **Status:** exploratory execution backtest; not preregistered, not promotable.
- **Verdict:** **REJECTED** for the robust variants; one in-sample near-miss is
  `EXPLORATORY_POSITIVE_NOT_PROMOTABLE`.
- **Production:** **NO-GO**.
- **Primary artifact:** `stage_d_fill_copy_2026-10-14_21/`
- **Reproducer:** `scripts/target_fill_copy_backtest.py`
- **Tests:** `scripts/test_target_fill_copy_backtest.py`
- **Superseded numbers:** every Stage D number reported before the
  2026-11-04 execution-model correction below. Do not cite the old tables.

## 1. Question

Stage C showed that the target's endogenous MERGE/CONVERSION actions are
reproducible from inventory. The remaining question is economic:

> If we observe the target's BUY fills and copy them with a realistic delay,
> visible depth, fees, and settlement, does the target's action path still make
> money?

This is a **copy-execution** test. It is not a new merge-only strategy. The
target's public BUY stream is the exogenous signal; our inventory manager uses
the Stage C rules:

- MERGE the largest matched inventory condition and sweep the full matched
  amount;
- otherwise CONVERT all NO positions above the amount threshold that maximizes
  immediate post-conversion mergeable inventory;
- hold residual to strict settlement.

## 2. Data and protocol

Sample:

- target events: 2026-10-14..21;
- 431 inventory-complete events;
- 59,342 target BUY signals;
- 38,163 signals with a causal book at `t + 30s` (64.3%);
- strict settlement outcomes from `data/settled_cache.json`.

Primary taker protocol:

- delay: **30 seconds**;
- side: same as target BUY;
- price: current visible ask + **1 tick**;
- size: min(target size, displayed ask depth);
- fee: **0** base, **0.5c** and **1c** stress;
- inventory: Stage C rules;
- unresolved positions: zero payout in `net_worst`, maximum residual payout in
  `net_best`.

Maker protocol:

- delay: 30 seconds;
- resting bid at the current best bid;
- fills from direct SELL prints or complement BUY prints;
- 25% queue/fill haircut per public print;
- 300-second resting window.

### 2.1 Execution-model correction (2026-11-04)

The first Stage D run had three execution-accounting defects:

1. maker fills were aggregated into one request-level fill, but inventory
   actions were timestamped at `exec_ts`, before the public print that supplied
   the fill;
2. multiple resting maker orders could each consume the same public print at
   the same queue haircut, double-counting fill capacity;
3. multiple simultaneous taker requests could each consume the same displayed
   ask depth from one book snapshot.

The corrected model:

- expands every maker request into print-level fill events;
- applies MERGE/CONVERSION only at the timestamp of the print that supplied
  the shares;
- allocates each public print's fill haircut once across competing resting
  orders, in execution-time priority order;
- allocates each visible ask-depth snapshot once across simultaneous taker
  requests.

Every Stage D artifact below was regenerated after this correction. The old
numbers are **superseded**, including the old unfiltered maker result of
`-$994.53`.

## 3. Results

### 3.1 Taker copy without a slippage filter

| metric | value |
|---|---:|
| events with fills | 425 / 431 |
| fills | 37,050 |
| BUY cost | $104,203.79 |
| BUY shares | 183,721.22 |
| MERGE / BUY shares | 35.5% |
| net worst | **-$5,796.97** |
| unit edge | **-3.16c/share** |
| event bootstrap 95% net | **[-$15.77, -$10.88]** |

The unfiltered taker copy is decisively negative.

### 3.2 Maker copy without a slippage filter

| metric | value |
|---|---:|
| maker-filled requests | 6,978 / 59,342 |
| maker fill events | 10,019 |
| BUY cost | $12,279.99 |
| BUY shares | 24,628.97 |
| MERGE / BUY shares | 22.4% |
| net worst | **-$1,101.97** |
| unit edge | **-4.47c/share** |
| event bootstrap 95% net | **[-$3.72, -$1.52]** |

Under the corrected shared-capacity model, maker execution does **not** reduce
the loss versus taker execution. It is worse per share and remains decisively
negative.

### 3.3 Slippage-filtered taker copy

The positive in-sample point estimates all skip a copy when our execution price
is worse than the target's observed fill price by a fixed threshold. The 1c
variant has the best point estimate.

| variant | fills | BUY shares | net | unit edge | event CI95 |
|---|---:|---:|---:|---:|---:|
| 0.5c max slippage | 3,672 | 27,007.89 | **+$269.14** | **+1.00c** | [-$0.80, +$1.73] |
| 1c max slippage | 6,424 | 44,764.39 | **+$346.51** | **+0.77c** | [-$0.80, +$2.15] |
| 2c max slippage | 10,299 | 63,895.40 | **+$303.84** | **+0.48c** | [-$1.05, +$2.20] |

The 1c variant is the best point estimate, but its event CI crosses zero.

Fee stress on the 1c variant:

| fee | net | unit edge | event CI95 |
|---|---:|---:|---:|
| 0 | +$346.51 | +0.77c | [-$0.80, +$2.15] |
| 0.5c/share | **+$122.69** | **+0.27c** | [-$1.33, +$1.62] |
| 1c/share | **-$101.13** | **-0.23c** | [-$1.86, +$1.11] |

The positive point estimate does not survive 1c fee stress.

### 3.4 Temporal extension — 2026-10-22..24

The same 1c slippage filter on the later-date extension:

- 69 events with fills;
- 980 fills;
- BUY cost $3,713.52;
- net **-$139.92**;
- unit edge **-2.02c/share**;
- event CI95 **[-$4.33, +$0.46]**.

The in-sample positive variant does not replicate on the later sample. The
extension is not a pristine holdout, but it is a direct contradiction of a
durable edge claim.

### 3.5 First-buy-only diagnostic

Copying only the first target BUY per condition, with the 1c slippage filter:

- 279 fills;
- net **+$21.29**;
- unit edge +0.92c;
- request coverage **45.0%**, below the 50% data gate;
- verdict **DATA_BLOCKED**.

This is too small to interpret as a strategy.

### 3.6 Maker with the 1c filter

- 4,401 maker-filled requests;
- 6,309 maker fill events;
- BUY cost $7,529.43;
- net **-$624.14**;
- unit edge **-4.06c/share**;
- event CI95 **[-$2.12, -$0.81]**.

Maker fills with the slippage filter remain negative.

## 4. Exact target-path comparison

For the same eight activity windows, the target's own exact activity P&L is:

| metric | target exact |
|---|---:|
| conditions | 2,629 |
| BUY shares | 306,610 |
| BUY cost | $157,087.96 |
| pair lock | +$1,450.56 |
| residual YES | -$240.30 |
| residual NO | +$239.72 |
| total | **+$1,449.98** |
| unit edge | **+0.47c/share** |

The target's exact fills/actions are positive. Our unfiltered taker copy of the
same behavior loses **-$5,796.97**, and the unfiltered maker copy loses
**-$1,101.97**. The execution gap is therefore not a small accounting detail; it
dominates the result.

## 5. Interpretation

### What this establishes

1. The target's action path is not enough by itself. Copying its BUY fills at
   visible taker prices loses badly.
2. A causal slippage filter can recover a positive in-sample point estimate,
   but the result fails fee stress, event confidence, and the later-date
   extension.
3. Maker fills are structurally closer to the target's mechanism, but the
   corrected print-capacity and fill-timestamp model makes the result more
   negative, not less.
4. The remaining gap is execution quality: queue priority, fill selection,
   cancel/replace, and order lifecycle. These are not observable in public
   fills.

### What this does not establish

- no positive durable strategy;
- no target-replication pass;
- no claim that MERGE or CONVERSION is alpha;
- no authorization to run PnL in production, paper, or live.

## 6. Decision

**Do not promote any Stage D variant.**

The 1c slippage-filtered taker copy is a useful near-miss, not a strategy. It
is positive in the in-sample point estimate but fails:

- event bootstrap CI;
- 1c fee stress;
- 2026-10-22..24 temporal extension.

The unfiltered taker and maker variants are outright rejected.

## 7. Next valid work

1. Obtain order-lifecycle or account-confirmed queue data.
2. Build a queue-position model only if submissions, cancels, replaces, and
   account fills are observable.
3. Pre-register the slippage-filtered copy hypothesis on a new, fully
   reconciled, non-overlapping sample if such data becomes available.
4. Do not tune slippage, delay, fee, size, or date filters on the current
   sample.

## 8. Reproduce

Unfiltered taker:

```bash
python3 scripts/target_fill_copy_backtest.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_d_fill_copy_2026-10-14_21 \
  --delay-seconds 30 --extra-ticks 1
```

1c slippage-filtered taker:

```bash
python3 scripts/target_fill_copy_backtest.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_d_fill_copy_slip1c_2026-10-14_21 \
  --delay-seconds 30 --extra-ticks 1 --max-slippage 0.01
```

Maker:

```bash
python3 scripts/target_fill_copy_backtest.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --prints data/tape/gt.jsonl --prints data/tape/trades.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_d_maker_copy_2026-10-14_21 \
  --delay-seconds 30 --maker --fill-fraction 0.25 --max-wait 300
```
