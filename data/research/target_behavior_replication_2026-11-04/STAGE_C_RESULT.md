# Stage C — Conditional Action-Sequence Replay

- **Date:** 2026-11-04
- **Status:** exploratory behavioral replay; not preregistered, not a PnL test.
- **Verdict:** `EXPLORATORY_RULES_SUPPORTED_NOT_PROMOTABLE`.
- **Production:** **NO-GO**.
- **Primary artifact:** `stage_c_action_sequence/`
- **Reproducer:** `scripts/target_action_sequence.py`
- **Tests:** `scripts/test_target_action_sequence.py`

## 1. Question

The prior Stage A question was ill-posed:

> Can a single-time model predict the target's final selected bucket set?

The observed set is produced by a sequence of fills and inventory operations. A
single-time classifier therefore cannot explain the path. Stage C asks a
different, causal question:

> Given the target's observed BUY/REDEEM stream and the current inventory
> vector, can we reproduce the target's endogenous MERGE and CONVERSION
> actions?

BUYs and REDEEMs are treated as **exogenous fills**, not as a strategy. The
replay is conditional on the timestamps at which the target actually performed
an endogenous action. It does not claim to predict when a BUY will arrive.

## 2. Data and integrity filter

Source inputs:

- target activity windows: `data/activity_windows/*.jsonl`;
- decoded conversion calldata:
  `data/research/conversion_inventory_2026-11-01/decoded_conversions_all.jsonl`;
- event inventory ledger:
  `data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl`;
- event dates: 2026-10-14 through 2026-10-21.

The ledger supplies explicit event markets, index mappings, and decoded
conversion bits. The activity stream is deduplicated with the same row identity
used by the ledger.

An event is evaluable only when replaying its observed actions from zero
inventory reproduces the ledger's final YES/NO balances within `1e-4` shares.

| item | count |
|---|---:|
| ledger events marked `inventoryComplete` | 431 |
| events with retained actions | 431 |
| final inventory reconciled | **417** |
| excluded for non-reconciliation | 14 |
| replay application errors | 0 |

The 417 reconciled events contain:

- 2,253 selected conditions;
- 1,670 conditions with both YES and NO BUYs;
- 296,952.07 BUY shares;
- 110,355.72 MERGE shares;
- 15,081 observed MERGE actions;
- 3,463 observed CONVERSION actions.

The split is post-hoc:

- development: 2026-10-14..18, 268 events;
- validation: 2026-10-19..21, 149 events.

This is not a pristine holdout. The rule was discovered while examining the
target's inventory mechanics, so the validation split is an internal stability
check, not an independent confirmation.

## 3. Rules tested

### 3.1 MERGE

At an observed MERGE timestamp:

1. compute matched inventory `min(YES_i, NO_i)` on every condition;
2. require the largest matched amount to be at least **1 share**;
3. choose the condition with the largest matched amount;
4. merge the full matched amount.

The 1-share floor is a dust threshold, not a fitted price parameter. It is
supported by the observed merge-size distribution and by the fact that the
target does not merge sub-share residuals.

### 3.2 CONVERSION

At an observed CONVERSION timestamp:

1. consider every positive NO balance as a candidate amount threshold `t`;
2. for each `t`, the index set is **all** conditions with `NO_i >= t`;
3. require at least two selected bits;
4. conversion amount is the minimum NO balance in that set;
5. choose the threshold that maximizes immediate post-conversion mergeable
   inventory, `sum_i min(YES_i_after, NO_i_after)`;
6. tie-break toward a larger conversion amount, then larger total NO, then a
   deterministic lower-index order.

This rule is materially different from a fixed `k=2` or a top-2 price basket.
The target's decoded conversions almost always equal all conditions whose NO
inventory clears the chosen amount. The amount is not an independent free
parameter: it is the minimum NO balance of the selected set.

MERGE is an inventory cleanup primitive. CONVERSION is a value-neutral NegRisk
inventory reshape. Neither is treated as alpha.

## 4. Results

### 4.1 Gate-style diagnostics

| metric | development | validation | all |
|---|---:|---:|---:|
| pair completion | 73.8% | 74.8% | **74.1%** |
| MERGE / BUY shares | 37.3% | 37.0% | **37.2%** |
| MERGE exact (condition + size) | 91.4% | 90.6% | **91.1%** |
| CONVERSION index-set exact | 83.5% | 83.3% | **83.4%** |
| CONVERSION amount exact | 80.5% | 80.9% | **80.6%** |
| CONVERSION exact (bits + amount) | 80.5% | 80.9% | **80.6%** |
| CONVERSION k exact | 83.5% | 83.3% | **83.4%** |
| endogenous action type | 99.8% | 99.9% | **99.8%** |
| post-conversion selected-bucket merge share | 100.0% | 100.0% | **100.0%** |
| conditional inventory-path cosine | 99.90% | 99.86% | **99.88%** |
| conditional inventory-path normalized L1 | 0.0068 | 0.0080 | **0.0068** |

All draft Stage C gates pass in this exploratory sample:

| gate | threshold | observed |
|---|---:|---:|
| clean evaluable events | >= 30 | 417 |
| pair completion | >= 60% | 74.1% |
| MERGE / BUY shares | >= 15% | 37.2% |
| CONVERSION bit exact | >= 50% | 83.4% |
| post-conversion selected merge | >= 95% | 100.0% |
| inventory-path cosine | >= 75% | 99.88% |

Passing these gates does **not** promote the strategy. The replay is conditional
on observed fill timestamps and observed target BUYs.

### 4.2 Event bootstrap

Deterministic event-level percentile bootstrap, 2,000 resamples:

| metric | point estimate | 95% interval |
|---|---:|---:|
| pair completion | 74.1% | 71.5%..75.9% |
| MERGE exact | 91.1% | 92.1%..93.3% |
| CONVERSION bit exact | 83.4% | 83.7%..87.5% |
| CONVERSION k exact | 83.4% | 83.7%..87.5% |
| conditional inventory-path cosine | 99.88% | 99.84%..99.92% |

The MERGE and CONVERSION intervals use event-equal-weight resampling, so they
are not numerically identical to the pooled action-weighted point estimates.

### 4.3 Date stability

| date | events | pair completion | conversion bit exact | inventory cosine |
|---|---:|---:|---:|---:|
| 2026-10-14 | 55 | 68.5% | 89.0% | 99.90% |
| 2026-10-15 | 56 | 75.3% | 79.3% | 99.93% |
| 2026-10-16 | 54 | 73.1% | 84.8% | 99.88% |
| 2026-10-17 | 51 | 76.3% | 84.0% | 99.88% |
| 2026-10-18 | 52 | 76.1% | 80.3% | 99.88% |
| 2026-10-19 | 54 | 74.0% | 84.6% | 99.90% |
| 2026-10-20 | 48 | 76.6% | 83.4% | 99.77% |
| 2026-10-21 | 47 | 73.7% | 81.2% | 99.92% |

The sign and magnitude are stable across all eight dates. There is no single
date carrying the result.

### 4.4 Conversion k distribution

| k | observed | predicted |
|---|---:|---:|
| 2 | 3,245 | 3,079 |
| 3 | 209 | 234 |
| 4 | 9 | 76 |
| 5 | 0 | 23 |
| 6 | 0 | 13 |
| 7 | 0 | 8 |

The rule over-predicts large index sets on a small number of threshold ties.
Exact index-set accuracy is 83.4%, but the k distribution is not yet perfectly
calibrated. This is a known residual error, not a reason to tune on the same
sample.

## 5. Temporal extension — 2026-10-22..24

A disjoint later-date extension was attempted with the full decoded
conversion file:

- 82 ledger events marked `inventoryComplete`;
- only **12** events reconciled to final inventory;
- 67 did not reconcile;
- 3 had replay application errors;
- verdict: **`DATA_BLOCKED_INSUFFICIENT_CLEAN_EVENTS`**.

Among the 12 clean events, the same rule produced:

- pair completion: 74.6%;
- MERGE exact: 89.1%;
- CONVERSION bit exact: 83.5%;
- post-conversion selected merge: 100.0%;
- conditional inventory path cosine: 99.72%.

This is consistent with the main result but is underpowered and fails the
30-event sample gate. It must not be described as independent validation.

## 6. What this changes

### Supported

1. The target's endogenous MERGE/CONVERSION path is strongly inventory-state
   dependent.
2. MERGE is nearly deterministic once matched inventory exists: choose the
   largest matched condition and sweep the full matched amount.
3. CONVERSION index sets are not arbitrary price buckets. They are the set of
   NO positions above a chosen amount threshold.
4. The threshold is selected to create immediately mergeable inventory.
5. The conditional inventory path tracks the target closely when BUY arrivals
   are supplied exogenously.

### Not supported

1. A causal first-leg side decision. The side model reaches only **56.7%** on
   the 10/24–26 diagnostic and remains **DATA_BLOCKED**.
2. Fill-arrival timing. BUYs are supplied from the target's public fills.
3. Order placement, cancel/replace, queue position, or account-level priority.
4. Execution quality, post-fill markout, or PnL.
5. A claim that MERGE or CONVERSION is alpha.

## 7. Why this is not the old merge-only mistake

The old merge/pair experiments started from a chosen price band or basket and
asked whether merge proceeds could make it profitable. That is not target
replication.

This experiment starts from the target's observed fill stream and asks whether
its **inventory-control actions** are reproducible. MERGE is not the thesis;
it is one deterministic response to matched inventory. CONVERSION is not a
profit source; it is a threshold-based inventory reshape.

The result explains why earlier conversion baskets failed: they chose fixed
index sets or top-price buckets without reconstructing the target's current
inventory vector. A fixed basket cannot reproduce a state-dependent threshold
action.

## 8. Remaining blockers

Stage C is **not formally passed**:

- the development/validation split is post-hoc;
- the sample overlaps prior target research;
- the temporal extension has only 12 clean events;
- BUY arrival is exogenous;
- side is fill-determined and DATA_BLOCKED;
- no order-lifecycle data exist.

At the time of this Stage C analysis, Stage D and Stage E were closed. They were
later run only as exploratory execution diagnostics and both were rejected;
see `STAGE_D_RESULT.md` and `STAGE_E_RESULT.md`. No paper arm or live order is
authorized from this result.

## 9. Next valid work

1. Build a causal fill-arrival model only if an independent tape and
   account-confirmed fill sample can be obtained.
2. Pre-register the Stage C threshold rule and evaluate on a new, fully
   reconciled event sample with at least 30 events.
3. Add event-level bootstrap and date stability to the frozen evaluation.
4. Keep Stage B side replication DATA_BLOCKED unless submissions, cancels,
   replaces, and queue position become observable.
5. Only after Stage B/C formal gates pass, proceed to Stage D execution and
   Stage E economics.

## 10. Reproduce

```bash
python3 scripts/target_action_sequence.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --conversions data/research/conversion_inventory_2026-11-01/decoded_conversions_all.jsonl \
  --start-date 2026-10-14 \
  --end-date 2026-10-21 \
  --train-end 2026-10-18 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_c_action_sequence
```

```bash
python3 -m pytest scripts/test_target_action_sequence.py -q
```
