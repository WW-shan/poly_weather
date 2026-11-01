# Probability-Side Event Pair Research: Findings and Failure Analysis

- **Date:** 2026-11-01 Asia/Shanghai
- **Status:** research-only; no viable candidate
- **Production decision:** **NO-GO**
- **Primary question:** Can the target's event-level range/pair/conversion logic be approximated by a causal, executable strategy that survives fees, unresolved risk, concentration, and date instability?
- **Short answer:** Not with the current data and direct-BUY approximation. Pair lock is real but thin; residual selection is the unsolved problem.

## 1. What was tested

The experiment deliberately avoided a static price-band definition. Each city-date event was treated as a portfolio:

1. At **30 hours before event end**, build the event ladder from the latest causal universe snapshot.
2. Require at least **70%** of the ladder to have a book no older than **3,600 seconds**.
3. Select the contiguous **five-bucket** window with the largest sum of YES mids.
4. Quote the selected side passively at best bid plus one tick.
5. After the first fill, allow the opposite side only when the pair cost is at most **1.00 - 0.01**.
6. Merge matched shares immediately.
7. Hold residual inventory to settlement.
8. Cap first-leg size at 5 shares, event open cost at $20, and date open cost at $500.

The direct-BUY model does **not** include conversion, queue position, or account-confirmed fills. It is therefore a lower-bound approximation of the target's inventory path, not a target clone.

## 2. Data and causal construction

- Sample: highest-temperature city-date events ending **2026-10-26 through 2026-10-30**.
- Causal catalog: **238 events / 2,320 conditions**.
- Eligible after the 70% book-coverage gate: **170 events / 850 selected conditions**.
- Selected-condition settlement coverage: **76.1%**; only **35 events** have full five-condition settlement.
- Frozen v2 tape: 1,449,130 numeric books, 75,496 empty books, 300,930 `gt` prints, 57,263 `trades` prints.
- Frozen v3 adds **336,382** point-in-time `pyes_ledger` rows.
- Catalog rows are taken only from snapshots at or before each event's decision time. Future universe rows are excluded.
- 2026-10-31 was checked as a possible confirmation sample: 47 causal events, 37 eligible, 185 selected conditions, only 64 resolved (34.6%), and zero fully settled events. It is **data-blocked**.

The frozen source files are large and local-only; byte counts and hashes are in `data/research/probability_side_pair_2026-10-26_30/ARCHIVE_MANIFEST.tsv`.

## 3. v1 exposed a real state-machine bug

v1 allowed the following sequence:

1. first side fills;
2. opposite side fills and the pair merges;
3. another opposite-side print fills **without a new first leg**;
4. the new one-sided position becomes residual.

This is not a valid pair-assembly state machine. It inflated fills and created unpaired NO exposure after completed YES/NO cycles. v1 is preserved as:

- `result_v1_buggy.json`
- `RESULT_v1_buggy.md`

It is **not valid evidence** for the strategy. The regression test is:

`test_simulate_event_cycle_reset_requires_new_first_leg_after_merge`

## 4. v2: corrected state machine

v2 resets after every full merge and requires a new allowed first leg before another opposite fill. It caps each condition at five cycles, based on the target's median of roughly four merges per condition (not tuned on v2 P&L).

| metric | v2 |
|---|---:|
| eligible events | 170 |
| selected conditions | 850 |
| selected settlement coverage | 76.1% |
| fills | 2,057 |
| buy cost | $3,027.20 |
| buy shares | 8,217.79 |
| completed pair cycles | 484 |
| pair completion | 45.1% |
| merge / buy shares | 29.4% |
| pair cost median | 0.980 |
| merge lock | **+$63.08** |
| residual P&L | **-$50.77** |
| unresolved cost | $34.93 |
| unresolved shares | 862.43 YES / 0 NO |
| resolved net P&L | **+$12.31** |
| unit edge | **+0.150c/share** |
| event-bootstrap 95% CI | **[-$61.75, +$88.64]** |
| top-5 event share | **276.2%** |
| all-unresolved-win total | +$839.80 |
| all-unresolved-loss total | **-$22.62** |

### v2 controls

| control | fills | net P&L | unit edge |
|---|---:|---:|---:|
| both sides first | 2,191 | +$18.65 | +0.206c |
| no pair completion | 965 | -$4.74 | -0.122c |
| all YES first | 2,063 | **+$26.77** | **+0.324c** |
| all NO first | 1,580 | -$7.07 | -0.113c |

The probability-side rule does **not** beat the simpler all-YES control. Pair completion adds value relative to no completion, but the residual book is still negative. The positive headline is a thin pair-lock plus a concentrated YES-tail lottery, not a stable two-sided edge.

### v2 stress

| stress | net P&L | all-win total |
|---|---:|---:|
| 0.5c per share per leg | **-$27.65** | +$825.86 |
| 1c per share per leg | **-$57.43** | +$795.46 |
| 50% print fill | +$4.49 | +$819.88 |

The strategy fails at 0.5c fee stress. Even if the actual Polymarket maker fee is zero, the gross edge is too thin to absorb queue/adverse selection or a modest execution haircut.

## 5. v3: fair-value veto did not help

v3 added a causal point-in-time weather-model veto:

- use the latest `pyes_ledger` p_yes at or before decision time, max age 3,600 seconds;
- buy YES only if `fair_yes - market_yes_mid >= 5c`;
- buy NO only if `market_yes_mid - fair_yes >= 5c`;
- skip the condition otherwise.

| metric | v3 |
|---|---:|
| eligible events | 169 |
| selected conditions | 620 |
| selected settlement coverage | 81.1% |
| fills | 1,484 |
| buy cost | $2,659.16 |
| buy shares | 5,964.49 |
| completed pair cycles | 365 |
| pair completion | 45.7% |
| merge / buy shares | 29.9% |
| merge lock | +$48.38 |
| residual P&L | -$41.34 |
| unresolved cost | $34.34 |
| unresolved shares | 470.41 YES / 40 NO |
| resolved net P&L | **+$7.04** |
| unit edge | **+0.118c/share** |
| event-bootstrap 95% CI | **[-$61.60, +$81.34]** |
| top-5 event share | **596.4%** |
| all-unresolved-win total | +$443.10 |
| all-unresolved-loss total | **-$27.31** |

### v3 controls

| control | fills | net P&L | unit edge |
|---|---:|---:|---:|
| both sides first | 1,660 | +$11.35 | +0.167c |
| no pair completion | 692 | +$9.17 | +0.326c |
| all YES first | 1,575 | **+$28.74** | **+0.456c** |
| all NO first | 1,253 | -$25.70 | -0.507c |

The fair-value veto made the result worse than v2 and worse than the all-YES control. It shifted the book toward NO, and the NO side lost. The model was also overconfident at extreme disagreement: conditions with 15c+ model edge were not profitable.

### v3 stress

| stress | net P&L | all-win total |
|---|---:|---:|
| 0.5c per share per leg | **-$14.99** | +$444.04 |
| 1c per share per leg | **-$20.64** | +$438.54 |
| 50% print fill | +$2.81 | +$429.06 |

Only one date was positive (2026-10-29, +$31.11); 10/26 was -$23.08 and 10/30 was -$1.67. The result is date-concentrated and fee-fragile.

## 6. Why previous positive backtests can look good

The new evidence explains the recurring failure pattern:

1. **Pair lock is real but small.** v2 earns +$63.08 merge lock on $3,027 buy cost, but residual loses -$50.77.
2. **The residual is a cheap-YES lottery.** v2 ends with 862 YES shares and zero NO shares unresolved. The all-win bound is large (+$839.80), but the all-loss bound is negative (-$22.62). A positive resolved headline can hide this.
3. **Profit is event-concentrated.** v2 top-5 event share is 276%; v3 is 596%. A few YES winners carry the sample.
4. **The edge is below plausible execution costs.** v2 is +0.150c/share gross; 0.5c fee stress turns it negative. Queue position, adverse selection, and latency are not modeled.
5. **The fair-value model is not a free fix.** It selected more NO and extreme edges; both were weak. The target fair-edge audit already showed overconfidence above 10c.
6. **Static price bands confuse role with price.** The same bucket can be a pair-lock leg, a residual tail, or a conversion source. Price alone does not identify the action.

## 7. What the target actually does that this model still lacks

The target's operating logic is supported by the earlier lifecycle study:

- contiguous range selection around the market-implied mode;
- two-sided first-leg mix, with YES-first contributing most pair lock;
- conversion in 388/392 lifecycle events;
- median roughly four merges per condition;
- immediate capital recycling after merge;
- selected residual exposure, not a uniform price band.

The missing pieces are not another band:

1. **Conversion-aware residual selection.** Need decoded `indexSet` values for the test sample. The local pilot has only 8 decoded transactions and 200 missing; no conversion-aware replay is valid without them.
2. **Queue and adverse-selection model.** Print-through fills are an upper bound. The target's 5-share scale, queue priority, and cancel/replace behavior are unobserved.
3. **Residual fair-value calibration.** The local p_yes model is useful but overconfident at extreme edges. A bounded edge band (for example 5-10c) is a hypothesis for a new sample, not a result to promote from this one.
4. **Maker rebate accounting.** The target earns roughly 30bp of buy notional in maker rebates in sampled windows. This is real economics, but it should be modeled separately and not mistaken for spread alpha.
5. **A new settlement-complete sample.** 2026-10-31 is only 34.6% resolved at selected conditions. Wait for a complete cache before using it.

## 8. Decision

- **No candidate is viable or promotable.**
- Do not tune cycle caps, price bands, or fair-edge thresholds on the 10/26-30 sample.
- Keep production **NO-GO**.
- The next experiment must be conversion-aware and settlement-complete, with a new independent sample and a queue/adverse-selection stress. The direct-BUY approximation has reached its useful limit.


## 8.1 Markout and maker rebate

A direct markout test using the frozen books and `scripts/adverse_selection.py`
shows that the simulated first-leg fills were **not immediately picked off**:

| version | +10m mean drift | +1h mean drift | +10m median |
|---|---:|---:|---:|
| v2 first legs | +0.131c | +0.006c | +0.400c |
| v3 first legs | +0.163c | +0.245c | +0.400c |

This is a genuinely positive diagnostic. It means the sample does not show the
classic immediate adverse-selection signature. But the gross edge is only
**0.150c/share** (v2) and **0.118c/share** (v3), almost exactly the +10m
markout. A small queue-position or execution haircut would erase the result.

Maker rebates are real but insufficient:

- target-derived rebate is roughly **30bp of buy notional**;
- v2 +30bp: net **+$21.39**, all-unresolved-loss **-$13.54**;
- v3 +30bp: net **+$15.01**, all-unresolved-loss **-$19.33**.

Rebates improve the headline but do not fix the unresolved tail or the
concentration. The corrected conclusion is therefore not “the fills are
adverse”; it is “the gross edge is too thin relative to its residual risk.”

## 8.2 Best control: all-YES-first

The strongest simple control was all-YES-first on the fair-value-filtered
conditions. It deserves separate reporting because it beat both the
probability-side policy and the fair-value policy:

| metric | all-YES control |
|---|---:|
| fills | 1,575 |
| buy cost | $2,486.13 |
| net P&L | **+$28.74** |
| all-unresolved-loss | **+$3.53** |
| unit edge | +0.456c/share |
| event-bootstrap 95% CI | **[-$19.00, +$75.78]** |
| top-5 event share | **68.2%** |
| 0.5c fee stress | **-$3.10** |
| 50% fill stress | +$20.24 |
| 50% fill all-loss | -$4.41 |

Even this control fails the 0.5c fee gate, the event-bootstrap gate, and the
top-5 concentration gate. At a 30bp maker rebate it reaches +$36.20 and
all-loss +$10.98, but top-5 remains about 54% and the CI still crosses zero.
The all-YES result is therefore a useful directional lead, not a viable
strategy.

## 9. External search addendum (2026-11-01)

A fresh arXiv search was completed and archived under
`data/research/target_logic_2026-11-01/literature/search_2026-11-01/`.
The most relevant new sources reinforce the NO-GO:

- **2610.26789** trains market-making agents on reconstructed Polymarket order-level data
  and still finds **no configuration with positive average held-out portfolio value**.
  It names adverse selection, delayed credit assignment, and unobservable individual
  orders as central problems.
- **2608.00666** shows that NegRisk conversion is the main executable inventory primitive:
  $1.086M of the estimated $1.12M arbitrage profit is converter-enabled. Our direct-BUY
  model omits the core recycling path.
- **2508.03474** and **2605.00864** show that combinatorial arbitrage is real but rare and
  short-lived; the NBA study finds single-market anomalies with a median duration of only
  **3.6 seconds**. Print-through fills are not a credible latency model.
- **2609.20017** finds CLOB makers profiting less from classical spread capture than from
  carrying an under-priced side to settlement — behavioral tail demand. This matches our
  residual-heavy decomposition and explains why pair lock alone is thin.
- **2610.13593** finds time-varying favorite-longshot bias: longshot overpricing at distant
  horizons and stronger favorite overpricing in the final 1-12 hours. A fixed 5c fair-edge
  threshold and a fixed 24-48h entry window are too coarse.

The external evidence therefore does not rescue the strategy. It raises the bar for the
next experiment: conversion-aware inventory, time-to-resolution state, and a queue/adverse-
selection model are mandatory.

Full addendum: `data/research/target_logic_2026-11-01/literature/SEARCH_ADDENDUM_2026-11-01.md`.
