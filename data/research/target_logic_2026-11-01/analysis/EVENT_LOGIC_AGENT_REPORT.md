# Target Event-Level Trading Logic: Agent Report

**Date:** 2026-11-01 (Asia/Shanghai)  
**Mode:** read-only research. No production code, v4 state, parameters, or prior evidence were modified.  
**Primary object:** the city-date event inventory path, not calendar-window or monthly P&L.

## Executive verdict

The observed behavior is best explained as a **constrained, state-dependent pair-assembly desk**:

1. select a contiguous subset of a city-date temperature ladder;
2. acquire a cheap first leg, often YES at a low price, but also NO at favorite prices;
3. complete through a direct opposite BUY, a conversion-created opposite position, or both;
4. MERGE quickly when matched inventory exists;
5. recycle capital and carry a selected residual to settlement.

Pair lock is the most stable economic base. Residual carry is a real but unstable second layer. Capital velocity is a strong operating constraint. Market making/rebate and weather/nowcast selection are plausible execution and selection layers, but neither alone explains the path.

The corrected continuous-lifecycle sample is **392 city-date events = 49 cities x 8 dates (2026-10-14 through 2026-10-21)**, with **2,195 resolved conditions**. It gives:

- direct two-sided BUY completion: **1,678 / 2,195 = 76.45%**;
- any MERGE: **1,880 / 2,195 = 85.65%**;
- synthetic direct-leg pair lock: **+$1,486.76**;
- residual: **+$427.20**;
- total: **+$1,913.96**, or **+0.620c per bought share**;
- YES-first share of pair lock: **68.61%**;
- NO-first share of pair lock: **31.39%**.

The prior 9-window finding is directionally correct: **YES-first contributes about 69.5% of pair lock in the 9w window file**, and **68.6% in the corrected continuous-lifecycle sample**. It is not universal: the broader 65-window first-leg artifact gives **59.4%**.

The most important correction is that “completion” cannot be defined only as “a BUY on each side.” **Conversion-created inventory is material**. At least **697 / 2,195 = 31.75%** of conditions show merge evidence before the first opposite BUY or with no opposite BUY at all. A pure BUY-side completion rate therefore understates the actual paired/merged inventory path.

## 1. Sample definitions and evidence hierarchy

### 1.1 Primary lifecycle sample

- Event dates: **2026-10-14 through 2026-10-21**.
- Universe: **49 cities x 8 dates = 392 events**.
- Conditions with a target BUY and a definite settlement outcome: **2,195**.
- Activity coverage: deduplicated raw activity from 2026-10-09 through the available 2026-10-25 partial windows, giving pre-entry coverage from 2026-10-08/09 and post-resolution coverage through 2026-10-25.
- Earliest first BUY in the sample: **2026-10-12 08:01:31 UTC**, well after the left coverage boundary.
- Median first entry: **39.80h before resolution**; 75.85% of first entries are 24-48h before resolution.
- All rows are highest-temperature markets unless explicitly stated.

The 8-date restriction is deliberate. It keeps the event panel balanced and avoids events whose first leg may predate the activity coverage or whose post-resolution conversion/merge path may be missing.

### 1.2 Robustness samples

| sample | unit | conditions/events | use |
|---|---|---:|---|
| Continuous lifecycle | 2026-10-14..21 events | 2,195 / 392 | primary path, event selection, merge/conversion |
| Frozen 9w pair file | 2026-10-14..22 24h windows | 2,719 / 515 | compare with prior event report; direct-BUY attribution |
| Frozen 65w first-leg file | sampled 24h windows | 28,515 resolved rows | broad price/side robustness, not lifecycle-complete |
| 65w activity economics | sampled windows, deduplicated | 21,445 / 4,965 | broad cash-like activity robustness |
| Lifetime closed/open snapshots | condition snapshot | 56,984 conditions | supporting only, not primary |

The 65w windows are sparse in event time. A first observed BUY in a sampled 24h window may be a later add or a completion, not the event’s true first leg. This is why the continuous 8-date sample is primary for completion and state claims.

### 1.3 Evidence hygiene

The following pre-existing artifacts were read and left untouched:

- `data/research/target_logic_2026-11-01/analysis/EVENT_LOGIC_REPORT.md`
- `data/research/target_logic_2026-11-01/analysis/event_logic_metrics.json`
- `scripts/target_event_logic.py`
- `scripts/test_target_event_logic.py`

This report is additive. It does not overwrite the 9w event report or its machine-readable metrics. No `__pycache__`, v4 state, production parameter, or unrelated evidence file was written.

## 2. Inputs and hashes

Key SHA-256 values at analysis time:

```text
be63fcdbd5531b2f4ad8914d5a05b9dc23b3be317ebffd81138087cdf22063e9  data/research/target_logic_2026-11-01/README.md
c74a0e0361693bef861cdd913577b923f42e5e8dbc737e50f31421636ef3c9b3  docs/superpowers/plans/2026-11-01-target-event-logic-research.md
b5182cf11fdd59fb471d6b6c1cbf289822bf7efc990fc639f61a844f44e1f36c  data/research/target_truth_2026-10-30/B_TARGET_MECHANISM.md
2cda50ab3d04f237a15cb50a7552d47e5674324c7622e80dd5c114859c76b67a  data/research/end_horizon/target_pair_selection_9w_2026-10-27.json
5e5f5270f7b729080ca42e19e3a934a19f74cdff2eebc1b526d0a9725c5d9560  data/research/end_horizon/target_first_leg_65w_2026-10-28.json
4b147041f5f02f428b5038163ca9b3b82f1e04a5fc63290c238667accdf785f2  data/research/target_replication_2026-10-30/activity_econ_all24h.json
a445b2be83755f3f793eab68ebca8f93df33b0df039b2c78d9d1b3f925b2ffd3  data/settled_cache.json
144577913385f9bbb155e47bdc8431864cc2e57cbe0055e31adcc06016fef83f  sha256-of-9w/10w-activity-file-hash-list
```

The last digest covers the sorted SHA-256 list for the 9w 24h activity files and the extended 10/09-10/25 reconstruction inputs. It is a bundle digest, not a file digest.

## 3. Definitions used

- **First leg:** chronologically first BUY in the condition over the full coverage span.
- **Direct BUY completion:** both YES and NO BUY rows exist.
- **Merge-confirmed completion:** at least one MERGE row exists for the condition.
- **Conversion-supported completion:** first MERGE occurs before the first opposite BUY, or a MERGE exists without an opposite BUY. This is a lower bound because conversion index sets are not available for every row.
- **Pair cost:** YES BUY VWAP + NO BUY VWAP, for conditions with both BUY sides.
- **Synthetic pair lock:** `merged shares x (1 - YES VWAP - NO VWAP)`.
- **Residual:** final settlement P&L on BUY shares not matched by synthetic merged shares.
- **Total:** synthetic pair lock + residual.
- **Naked leg:** a condition with one BUY side and no direct opposite BUY, regardless of whether conversion created opposite inventory.
- **Completion leg:** a BUY made when opposite inventory already exists, directly or through conversion. The BUY-only version is reported separately.

Pair lock and residual are **economic attribution**, not a cash ledger. Conversion can change which residual inventory reaches settlement. A complete cash reconciliation requires decoded conversion index sets and final token balances.

## 4. First-leg side, completion, timing, pair cost, and economics

### 4.1 Primary lifecycle aggregate

| metric | value |
|---|---:|
| resolved conditions | 2,195 |
| direct two-sided BUY completion | 1,678 (76.45%) |
| any MERGE | 1,880 (85.65%) |
| bought shares | 308,462.40 |
| synthetic merged shares | 90,152.74 |
| synthetic merge / bought shares | 29.23% |
| raw MERGE shares / bought shares | 37.93% |
| synthetic pair lock | +$1,486.76 (+0.482c/bought share) |
| residual | +$427.20 (+0.138c/bought share) |
| total | +$1,913.96 (+0.620c/bought share) |
| median pair cost | 0.97936 |
| pair cost <= 1.00 | 69.79% |
| pair cost <= 0.99 | 60.07% |
| median first price | 0.61 |
| median first size | 5 shares; p90 8 |
| median first entry | 39.80h before resolution |
| 24-48h first-entry share | 75.85% |
| median time to opposite BUY | 8.02h |
| completed within 15m | 5.01% |
| completed after 12h | 36.05% |

The direct two-sided completion rate and the merge-confirmed rate are not competing estimates of the same object. The first is a BUY-path statistic. The second is an inventory-conversion statistic.

### 4.2 First-side asymmetry

| first side | n | direct completion | bought shares | pair lock | residual | total | total edge |
|---|---:|---:|---:|---:|---:|---:|---:|
| NO | 1,297 | 74.40% | 179,325.78 | +$466.71 | +$471.65 | +$938.36 | +0.523c |
| YES | 898 | 79.40% | 129,136.62 | +$1,020.05 | -$44.45 | +$975.60 | +0.755c |

Additional first-side detail:

| metric | NO-first | YES-first |
|---|---:|---:|
| median first price | 0.85 | 0.09 |
| median pair cost | 0.98028 | 0.97720 |
| pair cost <= 1.00 | 67.36% | 73.07% |
| median time to opposite BUY | 8.77h | 7.07h |
| pair-lock share | 31.39% | 68.61% |
| total share | 49.03% | 50.97% |

The two sleeves are economically different:

- **YES-first** is primarily a pair-lock engine: **+$1,020.05 lock**, only **-$44.45 residual**.
- **NO-first** is primarily a residual-carry sleeve: **+$466.71 lock**, **+$471.65 residual**.
- The two total contributions are nearly equal, despite the large lock asymmetry.

### 4.3 Pair cost is a real state boundary

| pair cost state | n | pair lock | residual | total |
|---|---:|---:|---:|---:|
| <= 1.00 | 1,171 | +$2,885.76 | +$839.79 | +$3,725.55 |
| > 1.00 | 507 | -$1,398.99 | -$653.68 | -$2,052.67 |

Pair-cost <=1 is positive on both lock and total. Pair-cost >1 is negative on both. The target still accepts **507 / 1,678 = 30.21%** of direct pairs above 1.00. That is incompatible with a pure strict pair-lock maximizer. The likely explanations are residual selection, conversion reshaping, or imperfect execution; the data do not identify intent.

### 4.4 First-leg price/state table

All rows below include paired and unpaired conditions. “Edge” is total P&L per bought share.

| first state | n | completion | pair lock | residual | total | edge |
|---|---:|---:|---:|---:|---:|---:|
| NO 0.30-0.50 | 45 | 93.3% | +$61.95 | -$262.97 | -$201.03 | -3.06c |
| NO 0.50-0.70 | 297 | 97.0% | +$407.38 | -$800.74 | -$393.36 | -0.78c |
| NO 0.70-0.80 | 202 | 98.0% | +$221.87 | +$94.80 | +$316.67 | +0.80c |
| NO 0.80-0.90 | 247 | 90.3% | -$0.09 | +$636.99 | +$636.90 | +1.52c |
| NO 0.90-0.95 | 178 | 76.4% | -$49.80 | +$283.07 | +$233.27 | +1.09c |
| NO 0.95-1.01 | 327 | 23.9% | -$174.60 | +$518.01 | +$343.40 | +1.79c |
| YES 0.00-0.05 | 328 | 49.7% | +$308.19 | -$106.91 | +$201.28 | +0.59c |
| YES 0.05-0.10 | 130 | 89.2% | +$146.53 | +$242.88 | +$389.41 | +2.13c |
| YES 0.10-0.20 | 122 | 99.2% | +$148.29 | +$10.87 | +$159.17 | +0.78c |
| YES 0.20-0.30 | 123 | 98.4% | +$118.55 | +$43.67 | +$162.21 | +0.66c |
| YES 0.30-0.50 | 162 | 98.1% | +$297.65 | +$7.44 | +$305.08 | +1.12c |
| YES 0.50-0.70 | 33 | 100.0% | +$0.85 | -$242.40 | -$241.55 | -5.13c |

The high-completion / negative-total cells are not anomalies:

- **NO 0.50-0.70:** 97.0% completion, +$407.38 lock, but -$800.74 residual; total -$393.36.
- **YES 0.50-0.70:** 100% completion, +$0.85 lock, but -$242.40 residual; total -$241.55.

The low-completion / positive-total cells are residual-carry states:

- **NO 0.80-0.90:** 90.3% completion, approximately zero lock (-$0.09), +$636.99 residual.
- **NO 0.95-1.01:** only 23.9% completion, -$174.60 lock, but +$518.01 residual.

### 4.5 Same price with and without existing inventory

The same side-price band has different economics depending on whether it is an opening leg or a completion leg. The table below compares first-leg rows with second-leg rows in the same side-price band.

| side / price | opening n | opening lock | opening residual | opening total | completion n | completion lock | completion residual | completion total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| NO 0.50-0.70 | 297 | +$407.38 | -$800.74 | -$393.36 | 177 | +$306.55 | -$172.75 | +$133.80 |
| NO 0.80-0.90 | 247 | -$0.09 | +$636.99 | +$636.90 | 171 | +$303.98 | +$31.99 | +$335.98 |
| NO 0.90-0.95 | 178 | -$49.80 | +$283.07 | +$233.27 | 126 | +$165.83 | +$267.73 | +$433.56 |
| NO 0.95-1.01 | 327 | -$174.60 | +$518.01 | +$343.40 | 82 | +$82.50 | -$70.56 | +$11.94 |
| YES 0.00-0.05 | 328 | +$308.19 | -$106.91 | +$201.28 | 156 | +$96.64 | +$180.73 | +$277.36 |
| YES 0.30-0.50 | 162 | +$297.65 | +$7.44 | +$305.08 | 265 | +$188.30 | -$382.21 | -$193.91 |
| YES 0.50-0.70 | 33 | +$0.85 | -$242.40 | -$241.55 | 76 | +$115.06 | -$541.24 | -$426.17 |

Interpretation:

- A NO 0.50-0.70 BUY is a losing opening carry when naked, but a positive completion/merge leg when opposite inventory already exists.
- A NO 0.80-0.90 BUY is a residual-carry opening leg when naked, but a lock-producing completion leg when used to finish YES-first inventory.
- A YES 0.30-0.50 BUY is a positive opening assembly leg, but a negative completion leg in the observed mix.

This is the clearest evidence that **price alone is not the strategy state**.

### 4.6 Cheap YES: naked versus paired

| state | n | shares | pair lock | residual | total | edge |
|---|---:|---:|---:|---:|---:|---:|
| unpaired YES < 0.10 | 179 | 8,866.0 | $0.00 | -$59.05 | -$59.05 | -0.67c |
| all first YES < 0.10 | 458 | 52,089.1 | +$454.72 | +$135.97 | +$590.69 | +1.13c |

The blanket statement “cheap YES loses” is too coarse. **Standalone cheap YES loses; cheap YES-first pair assembly is a major positive engine.** The loss in the lifetime all-book cheap-YES sleeve is consistent with unpaired/open cheap-YES inventory, not with every cheap-YES print.

## 5. Merge, conversion, and actual inventory path

### 5.1 MERGE is the dominant completion evidence

| path statistic | value |
|---|---:|
| conditions with any MERGE | 1,880 / 2,195 = 85.65% |
| direct two-sided BUY | 1,678 / 2,195 = 76.45% |
| direct two-sided and MERGE | 1,655 |
| direct two-sided but no MERGE | 23 |
| MERGE with no direct opposite BUY | 225 / 2,195 = 10.25% |
| one-sided BUY conditions | 517 |
| one-sided BUY with MERGE | 225 / 517 = 43.52% |
| direct pairs with first MERGE before first opposite BUY | 472 / 1,655 = 28.52% |
| lower-bound conversion-supported conditions | 697 / 2,195 = 31.75% |

The 225 one-sided MERGE conditions are not “unpaired” in inventory terms. They have a MERGE print but only one BUY side. The missing opposite inventory must come from a conversion, an earlier position outside the reconstructed BUY set, or a token transfer. The 472 pre-opposite MERGE cases show the same pattern even when both BUY sides eventually exist.

### 5.2 Conversion is pervasive

- **388 / 392 events (98.98%)** contain at least one CONVERSION row.
- **3,566** deduplicated CONVERSION rows in the primary sample.
- Median **8** conversions per event; p90 **17**; maximum **30**.
- API notional: **$24,958.62**; median **$56.83** per event, p90 **$114.80**.

A separately decoded 373-conversion sample (2026-10-12 16:36 to 2026-10-13 11:31 UTC) shows the structural shape:

| conversion shape | count | share |
|---|---:|---:|
| 2 NO buckets burned | 354 | 94.9% |
| 3 NO buckets burned | 18 | 4.8% |
| 4 NO buckets burned | 1 | 0.3% |

Under the NegRisk identity, a conversion burns NO on selected buckets, pays cash, and mints YES on unselected buckets. It is value-neutral at execution, but it changes which residual inventory reaches settlement. It is therefore not P&L-neutral in outcome space.

The decoded sample is too small and too early to assign exact conversion index sets to the full primary sample. This is the largest unidentified accounting item in the study.

### 5.3 MERGE timing shows capital recycling

For the 1,183 cases where the first MERGE is after the first opposite BUY:

- median time from opposite BUY to first MERGE: **0.027h = 1.6 minutes**;
- 77.2% within 15 minutes;
- 85.0% within 1 hour;
- 91.7% within 6 hours.

Across all conditions with a MERGE, median time from first BUY to first MERGE is **3.51h**; p90 **22.55h**.

The 472 conversion-supported cases have a first MERGE a median of **8.98h before** the eventual opposite BUY. This is consistent with conversion creating the opposite inventory, followed by a NO BUY and a quick merge.

### 5.4 Capital cycle

From the 65 full 24h windows:

| metric | median | p90 | max |
|---|---:|---:|---:|
| buy notional/day | $18,863 | $26,645 | n/a |
| structural inflow/day | $19,585 | $26,321 | n/a |
| peak net cash outflow | $626 | $1,698 | $4,143 |

The desk buys roughly $19-27K/day while needing only a few hundred to a few thousand dollars of intraday float. This is a high-turnover, merge/conversion-recycled operation. Capital velocity is real, but it is better understood as a constraint/operating objective than as the source of edge.

## 6. Event-level selection: portfolio, not independent bucket bets

### 6.1 Coverage and shape

- 392 events: **49 cities x 8 dates**. The target traded every city-date event in the panel; the selection question is within-event, not which city-date events to enter.
- Available buckets per event: median **11**; distribution: 11 buckets (301 events), 10 (48), 9 (21), 8 (17), 7 (5).
- Traded conditions per event: mean **5.60**, median **5**, p10 **4**, p90 **7**.
- Weighted traded/available coverage: **52.88%**.
- Event-level coverage: mean **53.29%**, median **54.55%**, p10 **36.36%**, p90 **72.73%**.
- **94.90%** of selected bucket sets are contiguous (no gap in the numeric ladder).
- Median selected span is **54.55%** of the full ladder.

### 6.2 First-side mix at the event level

- Events with both YES-first and NO-first buckets: **359 / 392 = 91.58%**.
- Only-YES-first events: **6**.
- Only-NO-first events: **27**.
- Majority-NO-first events: **231**.
- Majority-YES-first events: **102**.
- Exactly tied events: **59**.

The target is not making one independent directional bet per bucket. It is constructing a mixed-side ladder across the event.

### 6.3 Ex-post winner centrality

This is an outcome-conditioned description, not proof of decision-time skill.

- The eventual winning bucket is in the selected set in **392 / 392 events = 100%**.
- A random contiguous window of the same length would include the winner in **286.0 / 392 = 73.0%** of events.
- Mean selected-bucket distance from the winner: **1.53 ranks**.
- Mean distance for a random contiguous window of the same length: **2.33 ranks**.
- Selected buckets within +/-1 rank of the winner: **1,154**.
- Random-contiguous expectation within +/-1: **831.3**.

The selected ladder is strongly centered on the eventual outcome, even after controlling for the fact that it is contiguous and about half the ladder. This is consistent with a weather/nowcast selection layer. It is not causal evidence because the analysis conditions on the realized winner and has no decision-time forecast feature.

### 6.4 Event-level P&L and concentration

| event-level metric | value |
|---|---:|
| mean direct completion | 77.45% |
| median direct completion | 80.0% |
| p10 / p90 completion | 57.1% / 100% |
| pair-lock-positive events | 310 / 392 = 79.08% |
| pair-lock-negative events | 80 |
| pair-lock-zero events | 2 |
| residual-positive events | 180 / 392 = 45.92% |
| total-positive events | 214 / 392 = 54.59% |
| total-negative events | 178 |
| pair-lock sum | +$1,486.76 |
| residual sum | +$427.20 |
| total sum | +$1,913.96 |

Event-cluster bootstrap (10,000 event resamples, 95% interval):

| metric | 95% interval |
|---|---:|
| pair lock | +$944.28 to +$1,940.63 |
| residual | -$647.77 to +$1,605.16 |
| total | +$932.65 to +$2,939.94 |
| mean direct completion | 75.74% to 79.14% |

Concentration:

- top 5% of events by pair lock: **+$539.12**, or **36.3%** of pair-lock sum;
- top 5% of events by residual: **+$1,651.70**, or **386.6%** of net residual;
- top 5% of events by total: **+$1,632.25**, or **85.3%** of total;
- top 10% of events by total: **+$2,251.23**, or **117.6%** of total.

Pair lock is broad-based. Residual and total are tail-concentrated.

## 7. Robustness: 9w and 65w samples

### 7.1 Frozen 9w direct-BUY attribution

The 9w file is a condition-level window attribution, not a full lifecycle reconstruction.

| metric | 9w value |
|---|---:|
| conditions / events | 2,719 / 515 |
| direct completion | 74.66% |
| pair lock | +$1,618.83 |
| residual | -$84.40 |
| total | +$1,534.44 |
| unit edge | +0.449c/share |
| synthetic merge / buy shares | 28.93% |
| median pair cost | 0.97989 |
| pair cost <= 1.00 | 68.92% |
| YES-first lock share | 69.49% |
| NO-first lock share | 30.51% |

The 9w sign pattern is the same as the primary lifecycle sample for the key state cells:

- NO 0.80-0.90: lock **-$14.48**, residual **+$718.76**, total **+$704.28**.
- NO 0.50-0.70: completion **94.9%**, lock **+$440.31**, residual **-$1,349.45**, total **-$909.15**.
- YES-first lock share **69.49%**.

### 7.2 65w first-leg robustness

The frozen 65w first-leg artifact has 28,515 resolved rows. Its direct first-leg aggregates are:

| first side | n | total | pair lock | residual |
|---|---:|---:|---:|---:|
| NO | 7,807 | +$4,998 | +$3,436 | +$1,561 |
| YES | 5,872 | +$5,278 | +$5,033 | +$246 |

YES-first lock share in the 65w artifact is **59.4%**, not about 70%. The continuous recent samples are around 69%, but the broader sample does not support a universal 70% claim.

A current read-only rerun over the 65 full windows gives:

- NO 0.80-0.90: lock **+$65.98**, residual **+$3,631.92**, total **+$3,697.90**. The near-zero-lock / residual-positive pattern is robust in direction.
- NO 0.50-0.70: lock **+$2,340.83**, residual **+$364.24**, total **+$2,705.07**. This does **not** reproduce the negative-total result from the continuous samples.
- The 65w NO 0.50-0.70 direct completion rate is only **61.8%**, versus **97.0%** in the continuous sample. Sparse window first-leg attribution cannot resolve lifecycle completion, so this sample is not a valid refutation of the continuous result.

### 7.3 65w activity economics

The broad activity reconstruction covers 21,445 known conditions and 4,965 events across 52 cities:

| metric | 65w value |
|---|---:|
| pair lock | +$8,871.98 |
| residual | +$9,942.91 |
| total | +$18,814.89 |
| unit edge | +0.992c/share |
| known conditions | 21,445 |
| unresolved/missing conditions | 749 |
| bounded total range | +$13,800.87 to +$31,771.46 |
| positive events | 2,726 |
| negative events | 2,225 |
| top-5 event share of total | 5.01% |

This sample supports a positive pair-lock base but shows that residual can dominate total in a broader, sparsely sampled window set. It is not a substitute for continuous event lifecycle accounting.

## 8. Objective-function comparison

| candidate objective | what it explains | what it fails to explain | verdict |
|---|---|---|---|
| Pair-lock maximization | positive lock in 9w, 65w, and lifecycle; strict <=1 cells strongly positive; 98.6% of direct pairs merge; rapid merge after completion | accepts 30.2% pair-cost >1 with negative lock/total; does not explain NO 0.8-1.0 residual carry | **primary base**, but constrained/relaxed |
| Residual carry | NO 0.80-0.90 near-zero lock / positive residual; NO 0.95+ low completion / positive residual; NO-first residual sleeve | residual sign is unstable: -$84 in 9w, +$427 in lifecycle, +$9.9K in 65w; only 45.9% of lifecycle events positive | **secondary amplifier**, not standalone |
| Capital velocity | 1.6-minute median merge after direct completion; 85% within 1h; 98.98% of events use conversion; high daily turnover / low peak float | does not choose side, price, bucket, or residual | **real operating constraint** |
| Market making / rebate | 64.2% of paired NO first legs at/inside bid; 52.2% of paired YES; small size; some rebate income | no SELL after 2026-08-05; merge/conversion/redeem are the exit path; rebates are not the main P&L | **execution style**, not primary objective |
| Weather / nowcast selection | 49 cities x 8 dates; 5.6 of 11 buckets; 94.9% contiguous; winner included 392/392 vs 73.0% random-contiguous expectation | ex-post winner conditioning; no decision-time forecast/tape model; cannot identify causal skill | **likely selection layer**, not identified alpha |

### Best composite description

**Constrained pair-lock maximization with state-dependent residual selection and a weather-bucket selection layer.**

More explicitly, the target appears to optimize:

```text
maximize expected pair lock per unit of capital and time
subject to:
  - event ladder coverage and bucket-selection constraints
  - completion risk and time-to-resolution
  - residual exposure / settlement outcome risk
  - capital float and merge/conversion recycling
  - queue/fill and adverse-selection constraints
```

This composite fits the path better than any single-objective label:

- pure pair-lock would reject the negative >1 pairs;
- pure residual carry would not explain the 85.65% merge-confirmed completion and rapid merge timing;
- pure capital velocity would not explain the side/price selection;
- pure market making would not explain the absence of SELL and the conversion-heavy inventory path;
- pure weather selection would not explain the pair/merge/conversion mechanics.

## 9. Facts, hypotheses, and unidentified causal skill

### Explicit facts from this analysis

1. The primary continuous sample contains 392 city-date events, 49 cities x 8 dates, and 2,195 resolved conditions.
2. Direct BUY completion is 76.45%; any-MERGE completion is 85.65%.
3. Pair lock is +$1,486.76; residual is +$427.20; total is +$1,913.96.
4. YES-first contributes 68.61% of pair lock; NO-first contributes 31.39%.
5. YES-first residual is negative (-$44.45); NO-first residual is positive (+$471.65).
6. Pair-cost <=1 cells are positive (+$3,725.55 total); >1 cells are negative (-$2,052.67 total).
7. NO-first 0.80-0.90 has approximately zero lock (-$0.09) and positive residual (+$636.99).
8. NO-first 0.50-0.70 has 97.0% direct completion and negative total (-$393.36).
9. Standalone cheap YES loses (-$59.05); paired cheap YES-first assembly is positive (+$590.69 total, +$454.72 lock).
10. 94.90% of selected bucket sets are contiguous; median traded/available coverage is 54.55%.
11. 91.58% of events mix YES-first and NO-first buckets.
12. The eventual winner is in the selected set in 392/392 events, versus 73.0% expected for a random contiguous window of the same length.
13. 388/392 events use CONVERSION; 3,566 conversion rows appear; median 8 per event.
14. At least 697/2,195 conditions (31.75%) show conversion-supported merge evidence.
15. Direct completion-to-merge median is 1.6 minutes; 85.0% merge within 1 hour.

### Hypotheses supported by the pattern

1. The target runs two sleeves: YES-first pair-lock assembly and NO-first favorite/residual carry.
2. Conversion is used to reshape residual inventory and/or create opposite inventory for merge, not merely as an incidental cash operation.
3. The target selects a contiguous forecast-centered ladder rather than making independent bucket bets.
4. Capital velocity is a first-class constraint: the target prefers quick merge and conversion recycling over holding large unmatched inventory.
5. The target accepts some pair-cost >1 because the event-level residual/selection objective can dominate the individual condition lock.

### Not identified

1. **Causal weather/nowcast skill.** The ex-post winner centrality is strong, but there is no decision-time forecast, model output, or pre-trade information set in this reconstruction.
2. **Exact conversion index sets for the full sample.** Only a 373-row decoded sample is available. Condition-level conversion effects are therefore a lower bound.
3. **Queue position, fill priority, cancellations, and maker intent.** Trade prints show price relative to book, not queue priority or fill probability.
4. **Whether >1 pairs are intentional residual selection or execution slippage.** The data show the outcome, not the decision rule.
5. **Whether the historical residual regime persists.** The residual sign is unstable across 9w, lifecycle, and 65w samples.
6. **End-to-end copyability.** The target’s fill selection, conversion index sets, and weather selection are not reproduced by the public print path.

## 10. Verification of the prior findings

| prior finding | status | evidence |
|---|---|---|
| YES-first contributed about 70% of pair lock in the 9w sample | **confirmed in 9w; recent continuous samples similar** | 9w: 69.49%; lifecycle: 68.61%; 65w: 59.4% |
| NO-first 0.80-0.90 had near-zero/negative pair lock but positive total from residual | **confirmed** | lifecycle: -$0.09 lock, +$636.99 residual; 9w: -$14.48 lock, +$718.76 residual; 65w current rerun: +$65.98 lock, +$3,631.92 residual |
| NO-first 0.50-0.70 had high completion but negative total | **confirmed in continuous samples; not in sparse 65w** | lifecycle: 97.0% completion, -$393.36 total; 9w: 94.9%, -$909.15; 65w: 61.8%, +$2,705.07 |
| Standalone cheap YES loses | **confirmed for unpaired cheap YES** | lifecycle unpaired YES <0.10: -$59.05; 9w unpaired <0.10: -$148.37; lifetime all-book cheap YES is a large loss in the prior audit |
| Cheap YES as a blanket loss | **rejected** | paired cheap YES-first assembly is positive: +$590.69 total and +$454.72 lock in lifecycle |
| YES-first pair assembly is a major engine | **confirmed** | 68.61% of lifecycle pair lock; +$1,020.05 lock on 898 first-YES conditions |

## 11. Limitations and accounting warnings

1. The primary sample is an 8-day recent regime, not a forward test.
2. The 65w sample is sparse in event time; first-leg completion rates are downward-biased for lifecycle completion.
3. Pair lock and residual are synthetic direct-BUY attribution, not actual cash. Conversion-created inventory can change the true residual path.
4. The 225 one-sided MERGE conditions prove the BUY-only state model is incomplete. They should not be called unpaired without qualification.
5. The exact conversion index sets for most rows are unavailable. The 31.75% conversion-supported lower bound is not the full conversion effect.
6. 26 lifecycle rows have a first BUY timestamp after the metadata end timestamp (negative hours-to-end). These are a small timing/metadata anomaly and are excluded from timing interpretation where relevant.
7. Book-feature coverage is only about 50-52%. Execution style is descriptive, not a fill-probability model.
8. The winner-centrality result is outcome-conditioned. It cannot be used as a causal weather-skill estimate.
9. No order-level cancellation, queue, adverse-selection, or forward-fill evidence is included here.
10. No production promotion is implied. The production decision remains NO-GO.

## 12. Bottom line

The target is not best described by a single static price band, a monthly P&L pattern, or a pure market-making label.

The strongest event-level description is:

> **A ladder-selecting, conversion-heavy pair-assembly desk that uses YES-first cheap inventory to generate most of its pair lock, uses NO-first favorite inventory to carry selected residual outcomes, and relies on rapid MERGE/conversion recycling to keep capital velocity high.**

Pair lock is the stable base. Residual is the volatile amplifier. Weather selection is the most plausible selection layer but remains causally unidentified. Conversion is not a side detail; it is a core part of the inventory path and the largest remaining accounting uncertainty.

