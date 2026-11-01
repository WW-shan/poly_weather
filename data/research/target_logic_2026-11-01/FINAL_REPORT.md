# Target Event-Level Logic: Final Research Report

- **Date:** 2026-11-01 Asia/Shanghai
- **Scope:** target-wallet mechanism, event-level inventory logic, external literature, archive, and one preregistered pilot backtest.
- **Production decision:** **NO-GO**. No real money, no leverage, no reduction of production gates.
- **Research status:** the mechanical pair-assembly hypothesis survived the pilot's completion test; the net-profit hypothesis did **not** survive.

---

## 1. Executive summary

The old research question was:

> Which price band or calendar window made money?

That question mixed three different objects: outcome attribution, execution
evidence, and trading logic. This study replaced it with:

> Given the target's current inventory, market state, event structure, and time
> to resolution, what action does it take, and what objective explains it?

The strongest supported description is:

> **The target is a ladder-selecting, conversion-heavy pair-assembly desk.**
> It selects a contiguous temperature range, acquires one leg passively, uses
> direct opposite BUY or conversion-created inventory to complete pairs, merges
> quickly to recycle capital, and carries selected residual exposure to
> settlement.

The target is not best described as a static NO price-band trader, a pure
weather predictor, or a risk-free merge arbitrage.

---

## 2. Target mechanism: facts

### 2.1 Primary lifecycle sample

The corrected continuous-lifecycle sample is **392 city-date events / 2,195
resolved conditions** across 49 cities × 8 dates (2026-10-14 through 2026-10-21).

| metric | value |
|---|---:|
| direct two-sided BUY completion | **76.45%** |
| any MERGE | **85.65%** |
| synthetic merge / bought shares | **29.23%** |
| pair lock | **+$1,486.76** |
| residual | **+$427.20** |
| total | **+$1,913.96** |
| unit edge | **+0.620c/share** |
| YES-first share of pair lock | **68.61%** |
| NO-first share of pair lock | **31.39%** |

### 2.2 The event is the portfolio

- median **5 of 11** buckets traded;
- **94.9%** of selected sets are contiguous;
- **91.6%** of events mix YES-first and NO-first buckets;
- median first entry **39.80h** before resolution;
- **75.85%** of first entries are 24–48h before resolution;
- median time to opposite BUY: **8.02h**;
- only **5.01%** complete within 15 minutes; **36.05%** take more than 12h.

### 2.3 State-dependent economics

The same price band has different meaning depending on existing inventory:

- NO 0.50–0.70 as a naked opening leg: **97.0% completion**, +$407.38 pair lock, but **−$800.74 residual** and **−$393.36 total**.
- NO 0.80–0.90 as an opening leg: **90.3% completion**, **−$0.09 pair lock**, but **+$636.99 residual** and **+$636.90 total**.
- YES 0.00–0.10 as an opening leg: **+$308.19 pair lock**, **−$106.91 residual**, **+$201.28 total**.
- Unpaired cheap YES below 0.10: **−$59.05**; paired/all cheap YES-first assembly: **+$590.69**.
- Pair cost ≤1: **+$2,885.76 lock / +$3,725.55 total**.
- Pair cost >1: **−$1,398.99 lock / −$2,052.67 total**.

This is the clearest evidence that price alone is not the strategy state.

### 2.4 Conversion is core

- **388 / 392 events (98.98%)** contain at least one conversion;
- at least **697 / 2,195 conditions (31.75%)** show conversion-supported merge evidence;
- median **8 conversions per event**; p90 17; max 30;
- median time from opposite BUY to first MERGE: **1.6 minutes**;
- **85.0%** of those merges occur within one hour.

Conversion is value-neutral at execution under the NegRisk identity, but it
changes which residual inventory reaches settlement. It can create the opposite
inventory needed for a merge. A direct-BUY-only state machine is therefore an
approximation, not a full target replication.

### 2.5 Winner centrality is not unique

The target's selected range contains the eventual winner in **392/392**
lifecycle events, versus a 73.0% random-contiguous expectation.

But in the preregistered pilot, a decision-time **market-implied top-5
contiguous range** also contained the winner in **41/41** events.

Therefore, winner centrality alone is **not evidence of proprietary weather
skill**. The target's differentiator is more likely in conversion-aware
residual selection and execution, not in simply picking the winning range.

---

## 3. Robustness and sample dependence

| sample | pair lock | residual | total | note |
|---|---:|---:|---:|---|
| continuous lifecycle (392 events) | +$1,486.76 | +$427.20 | +$1,913.96 | primary path |
| 9w direct-BUY (515 events) | +$1,618.83 | −$84.40 | +$1,534.44 | window attribution |
| 65w activity (4,965 events) | +$8,871.98 | +$9,942.91 | +$18,814.89 | sparse windows |

The sign of some price-band cells is not stable:

- NO 0.50–0.70 is negative in the recent continuous samples but positive in the
  sparse 65w sample, where lifecycle completion is only 61.8%;
- residual is negative in the 9w sample, positive in the lifecycle sample, and
  large positive in the 65w sample;
- YES-first pair-lock share is about 69% in recent continuous samples but 59.4%
  in the broader 65w sample.

The correct conclusion is not “one band is stable.” It is:

> **Pair lock is the broad base; residual is the unstable amplifier; the
> lifecycle path is the right unit of evidence.**

---

## 4. External literature constraints

The targeted arXiv review covered 94 unique records and selected 17 sources.
The most important constraints are:

1. **Prediction-market market making is a joint inventory + settlement-risk
   problem.** Optimal quotes depend on inventory, beliefs, time to resolution,
   and risk aversion. (Feil & Nendel, 2026)
2. **Pair/complete-set arbitrage is executable only with depth and protocol
   support.** Payoff-space no-arbitrage is not the same as protocol-executable
   arbitrage; conversion can reduce capital lock-up and enable inventory
   recycling. (Shi & Zhai, 2026; Gebele et al., 2026)
3. **Weather market prices can be better than public forecasts.** A market-
   implied forecast beat the best public NBM product in 6/7 cities. A public
   weather model is not automatically alpha. (Crosier, 2026)
4. **Weather favorite-longshot bias is time-varying.** Favorite overpricing is
   strongest in the final 1–12 hours; simple price-band rules are insufficient.
   (Qiu & Qiu, 2026; Cardozo et al., 2026)
5. **Calibration is conditional on domain, horizon, and trade size.** Prices
   cannot be treated as universal probabilities. (Le, 2026)
6. **Microstructure data quality matters.** Public Polymarket trade direction
   agrees with on-chain ground truth only about 59% of the time; arrival proof,
   adverse selection, and fill probabilities must be modeled. (Polymarket
   anatomy, 2026; Lalor & Swishchuk, 2024)

Full review: `literature/LITERATURE_REVIEW.md`.

---

## 5. Pilot backtest

### 5.1 Design

One frozen configuration:

- decision time: **30h before resolution**;
- select the contiguous **5-bucket** window with the highest sum of YES mid
  prices;
- require at least **70%** ladder book coverage;
- quote YES and NO passively at best bid + 1 tick;
- size **5 shares**;
- only complete if pair cost ≤1 with at least 1c edge;
- merge immediately;
- hold residual to settlement;
- no conversion model;
- $20 event cap; peak aggregate open cost reported against $500.

Prereg: `backtest/PREREG.json`.

### 5.2 Result

| metric | value |
|---|---:|
| eligible events | **41** |
| fills | **1,895** |
| buy cost | **$3,635.13** |
| pair completion | **79.0%** |
| merge / buy shares | **43.6%** |
| median pair cost | **0.972** |
| merge lock | **+$136.29** |
| residual P&L | **−$140.81** |
| net P&L | **−$4.52** |
| unit edge | **−0.057c/share** |
| event-bootstrap 95% CI | **[$−53.34, +$45.67]** |
| winner in selected range | **41/41** |
| rejected by pair cap | **7,777** |
| peak aggregate open cost | **$301.83** |

The pilot **failed the preregistered net-P&L continuation rule**. It is
**STOP / INCONCLUSIVE**, not a profitable strategy.

### 5.3 What the pilot proves and does not prove

It proves that the mechanical pair-assembly layer can be reproduced in a
partial-coverage print-through simulation:

- high completion;
- high merge ratio;
- median pair cost below 1;
- positive pair lock.

It does not prove net profitability:

- residual P&L was **−13.87c per residual share** on 1,015 residual shares;
- the loss was broad across events and sides;
- conversion was not modeled;
- fills were not queue-accurate;
- no account-confirmed fills or fees were used.

The central finding is:

> **Pair assembly is not the bottleneck. Residual selection and conversion
> are.**

Detailed analysis: `backtest/PILOT_ANALYSIS.md`.

---

## 6. What is still blocked

A target-faithful event-level replay is still blocked by:

1. conversion index sets are undecoded for most activity rows;
2. the full event bucket catalog is missing for most traded events;
3. opening inventory at window boundaries is missing;
4. historical arrival proof is incomplete;
5. only top-of-book is available; queue position is unobserved;
6. no account-confirmed fills, fees, or reconciled cash ledger.

The repository can support a **conversion-decoded pilot**, but not a full
target-faithful 30-day replay yet.

---

## 7. Decision and next steps

### Decision

- **NO-GO** for live trading.
- v4 remains a **NO-only control**, not a target-like main experiment.
- The old static price-band research is historical evidence only.
- Do not tune the pilot's range or pair cap post hoc.

### Next steps, in order

1. Decode conversion index sets for the 41 pilot events.
2. Build a conversion-aware event inventory ledger with merge, redeem, and
   residual state.
3. Re-run the **same frozen** range/pair policy with conversion.
4. Add a decision-time residual-selection model and validate it on event-level
   holdout.
5. Only after conversion-aware evidence, consider a forward paper pilot.
6. Require account-confirmed fills before any live discussion.

---

## 8. Archive

- `archive/ARCHIVE_README.md` — archive policy and evidence levels.
- `archive/ARCHIVE_INDEX.md` — question-based index.
- `archive/ARCHIVE_MANIFEST.tsv` — verified snapshot of 9,761 files.
- `analysis/EVENT_LOGIC_REPORT.md` — reproducible event-level metrics.
- `analysis/EVENT_LOGIC_AGENT_REPORT.md` — lifecycle/conversion deep dive.
- `analysis/TARGET_POLICY.md` — policy synthesis.
- `literature/LITERATURE_REVIEW.md` — external research constraints.
- `backtest/INFRASTRUCTURE_REVIEW.md` — replay infrastructure and blockers.
- `backtest/STRATEGY_DESIGN.md` — new strategy design.
- `backtest/PREREG.json` — frozen pilot protocol.
- `backtest/RESULTS.md` — pilot aggregate and event table.
- `backtest/PILOT_ANALYSIS.md` — post-run diagnostics.

**Bottom line:** the target is a real pair-assembly/conversion desk, but the
mechanism is not yet a net-positive strategy for us. The next honest step is
conversion-aware inventory research, not another price-band sweep.

---

## 9. Addendum: execution-gate corrections and post-study holdout

**Date:** 2026-11-01
**Status:** supersedes the pilot inference only; all prior evidence is preserved.

### 9.1 Code defects found during the final audit

Three defects were found and fixed with regression tests:

1. The simulator accepted prints after the frozen 24-hour entry cutoff.
2. The pilot runner hardcoded `max_book_age=300s` even though its preregistration
   specified `3600s`.
3. The aggregate peak-open-cost calculation omitted per-fill fees.

These are material: the original pilot result is not a valid estimate of the
frozen strategy, and the first “gate-only” rerun is also not valid because it
still used the wrong book age.

### 9.2 Corrected pilot results

| run | gate | book age | fills | net P&L | 95% CI | top-5 share |
|---|---|---:|---:|---:|---:|---:|
| original archived pilot | none | 300s | 1,895 | **-$4.52** | [-$53.34, +$45.67] | n/a (net < 0) |
| intermediate gate-only fix | 24h | 300s | 540 | **+$17.37** | [-$30.38, +$65.19] | 176.4% |
| prereg-consistent correction | 24h | 3600s | 572 | **+$4.84** | [-$40.87, +$52.44] | 641.3% |

The prereg-consistent corrected pilot is **+$4.84**, not -$4.52 and not
+$17.37. It remains statistically inconclusive. Under the full-5 control:

- 0.5c fee stress: **-$2.16**;
- 1c fee stress: **-$26.92**;
- 50% print-fill stress: **-$2.49**.

The mechanical pair-assembly conclusion survives, but the net-profit
hypothesis still does not.

### 9.3 Corrected post-hoc edge split

The archived post-hoc top-edge result was computed without the entry gate. The
prereg-consistent correction is:

| slice | net P&L | 95% CI | top-5 share |
|---|---:|---:|---:|
| top edge | **+$5.42** | [-$1.77, +$16.61] | 135.3% |
| edges {0,4} | **+$5.73** | [-$2.82, +$17.67] | 133.1% |
| middle3 | **-$0.89** | [-$45.62, +$42.93] | n/a |
| bottom edge | **+$0.31** | [-$2.91, +$3.59] | 736.4% |

The old top-edge `+$12.92` is therefore **superseded for inference**. The
corrected signal is smaller and not distinguishable from zero.

### 9.4 Primary post-study holdout: 2026-10-25

The 10/16–10/22 sample was audited before P&L and found to overlap the broader
392-event lifecycle and 515-event research panel. It was demoted to a
replication sample. The primary holdout is **2026-10-25**, which has:

- 49 highest-temperature events;
- 30 coverage-feasible events;
- 30/30 resolved top-edge outcomes;
- zero overlap with the pilot, lifecycle sample, or research panel.

Top-edge result:

| metric | value |
|---|---:|
| eligible events | 30 |
| fills | 71 |
| buy cost | $108.32 |
| pair completion | 35.7% |
| merge lock | +$2.16 |
| residual P&L | -$1.61 |
| net P&L | **+$0.55** |
| unit edge | +0.201c/share |
| 95% CI | **[-$12.93, +$14.53]** |
| top-5 event share | 1361.1% |
| 0.5c fee stress | +$1.22 |
| 1c fee stress | **-$0.23** |
| 50% fill stress | +$1.07 |
| verdict | **INCONCLUSIVE** |

The candidate failed the fill-count, confidence-interval, concentration, and
1c-fee robustness conditions. It is not a validated strategy.

The full-5 control was positive on the same date:

- base: **+$28.68**, CI **[-$15.17, +$73.02]**;
- 0.5c fee: **+$13.64**;
- 1c fee: **+$5.17**;
- 50% fill: **+$22.64**.

Its confidence interval still crosses zero. It is a research lead, not a
promotable strategy.

### 9.5 Replication: 2026-10-16 through 2026-10-22

This sample is pilot-disjoint but research-overlapping. It is **not**
confirmatory.

| variant | net P&L | 95% CI | positive dates | 0.5c fee |
|---|---:|---:|---:|---:|
| top edge | **+$0.97** | [-$19.80, +$22.25] | 3/7 | **-$2.38** |
| full5 | **+$10.71** | [-$84.11, +$105.40] | n/a | **+$6.53** |
| edges {0,4} | **+$10.00** | [-$18.36, +$38.00] | n/a | not run |
| bottom edge | **+$9.04** | [-$8.73, +$27.69] | n/a | not run |
| top-edge NO carry | **+$8.56** | [-$18.60, +$31.24] | n/a | not run |

Top-edge replication verdict: **REPLICATION_INCONCLUSIVE**. Full5 at 1c fee is
**-$43.80**. No variant clears the required confidence and robustness gates.

### 9.6 Current research conclusion

- **Validated live/paper strategies: 0.**
- **Feasible production strategies: 0.**
- **Validated profitable strategies: 0.**
- **Strongest remaining research lead:** full-5 pair assembly with the 24-hour
  entry gate, but its confidence intervals cross zero and its fee sensitivity is
  inconsistent across samples.
- **Top-edge-only candidate:** not supported; the corrected pilot, primary
  holdout, and replication all fail the robustness gates.
- **Conversion-aware replication:** blocked by missing decoded `indexSet`
  calldata for 200/208 pilot conversion transactions.

A fresh live literature search was attempted on 2026-11-01, but DNS and
RPC access failed. The external evidence base therefore remains the
archived 17-source review in `literature/LITERATURE_REVIEW.md`; no new
live search result is claimed.

The next honest experiment is a new preregistered test of full-5 pair assembly
on untouched post-study dates, with decoded conversion data and
account-confirmed fills. Do not keep tuning top-edge on the same samples.

Production remains **NO-GO**.

### 9.7 Existing low85 candidate fails a new post-study date

The repository's strongest pre-existing static candidate was `low85 at-cap 3c`
(NO 0.80–0.85, 24–48h, 250 shares, pair completion at 3c). Its historical
clean-six result was **+$1,359.66 / +7.063c**, and its OOS b22+b23 result was
**+$381.33 / +8.463c**.

A new b25 test was frozen before running:

- window: `2026-10-24T12:00:00Z` through `2026-10-25T12:00:00Z`;
- frozen tape: `data/research/_frozen/tape_20261025T1850Z`;
- frozen resolution times: `data/research/_frozen/resolution_20261026T2042Z/resolution_times.json`;
- current settled cache: `data/settled_cache.json`, covering 520/520 b25 conditions;
- queue stress: 2× and 4×.

| metric | 2× | 4× |
|---|---:|---:|
| fills | 107 | 70 |
| buy cost | $1,804.03 | $1,477.68 |
| realized total | **-$207.30** | **-$178.96** |
| unit edge | **-9.389c** | **-10.009c** |
| settlement coverage | 75.09% | 71.70% |
| unresolved cost | $430.30 | $406.10 |
| all-unresolved-win total | **-$107.38** | **-$84.84** |
| all-unresolved-win unit edge | **-4.863c** | **-4.745c** |

The all-unresolved-win bound is decisive: even if every unresolved NO position
wins, the candidate remains negative and below the 3.83c production threshold.
The rejection does not depend on the unresolved 10/26 Toronto/Hong Kong
positions.

The first b25 attempt used a stale resolution cache with only 27.17% coverage;
it is preserved as `low85_b25_2x_stale_resolution.json` and is not valid
evidence.

This rejects the static low85 band on a new date. It also confirms that the
historical clean-six/OOS result was regime/sample dependent and cannot be used
as a durable strategy. The running v4 paper arm is a different q8090/low5070
configuration and remains under its own 30-day gate; it is not validated by
this result.

Detailed evidence:

- `holdout/LOW85_B25_RESULTS.md`
- `holdout/LOW85_B25_PREREG.json`
- `holdout/low85_b25_summary.json`
- `holdout/low85_b25_2x.json`
- `holdout/low85_b25_4x.json`


### 9.8 b25 settlement and replay audit closure

The final b25 runs use `holdout/b25_settled_filtered.json`, not the live
`data/settled_cache.json` directly. The filtered cache is the current settlement
cache intersected with the frozen resolution-time universe, contains 8,635
condition outcomes, covers all 520 b25 conditions, and has SHA-256
`fc06bd0641ecffe875973b8e92e44ecb77e4fa53ab1be0ddf2451b3c2332816e`.

Both final runs pass `scripts/audit_replay.py` with zero errors:

| run | audit status | errors | independently rebuilt realized |
|---|---|---:|---:|
| 2× | **PASS** | 0 | -$207.30 |
| 4× | **PASS** | 0 | -$178.96 |

The two unfiltered runs are retained as
`low85_b25_2x_unfiltered.json` and `low85_b25_4x_unfiltered.json`; they are
superseded because they fail the resolution-time check. The stale-resolution
run remains archived as invalid evidence. The audited filtered results therefore
strengthen, rather than weaken, the rejection of low85.


### 9.9 Probability-side event pair research: no viable candidate

A new event-level experiment tested a target-like mechanism rather than another
static price band. At 30 hours before event end, it selected the contiguous
five-bucket window with the largest sum of decision-time YES mids, took one
side first, completed the opposite side only at a sub-one pair cost, merged
matched shares, and held residual inventory to settlement. The sample was
2026-10-26 through 2026-10-30.

The first run exposed a state-machine bug: after a full merge, the simulator
could accept an opposite-side fill without a new first leg. That version is
preserved as invalid evidence. The corrected version resets after every full
merge and caps each condition at five cycles.

| version | net P&L | 0.5c fee | all-unresolved-loss | top-5 share | verdict |
|---|---:|---:|---:|---:|---|
| v1 (buggy) | +$22.14 | +$7.88 | -$35.05 | 164.0% | INVALID |
| v2 (cycle reset) | **+$12.31** | **-$27.65** | **-$22.62** | **276.2%** | INCONCLUSIVE |
| v3 (fair-value veto) | **+$7.04** | **-$14.99** | **-$27.31** | **596.4%** | INCONCLUSIVE |

The corrected result is not viable:

- pair lock is **+$63.08**, but residual P&L is **-$50.77**;
- unresolved inventory is **862.43 YES / 0 NO shares**;
- all-unresolved-win is +$839.80, but all-unresolved-loss is -$22.62;
- the all-YES control earns **+$26.77**, more than the probability-side policy;
- v3's fair-value veto reduces net P&L and shifts the book toward losing NO
  trades; only one date is positive;
- 0.5c per-share-per-leg stress is negative in both v2 and v3.

The 2026-10-31 sample is data-blocked for confirmation: 37 eligible events and
185 selected conditions, but only 64 resolved (34.6%) and zero fully settled
events. Do not tune this family on the 10/26-30 sample.

Detailed evidence:

- `data/research/probability_side_pair_2026-10-26_30/README.md`
- `data/research/probability_side_pair_2026-10-26_30/SUMMARY.json`
- `data/research/probability_side_pair_2026-10-26_30/RESULT_V2.md`
- `data/research/probability_side_pair_2026-10-26_30/RESULT_V3.md`
- `data/research/target_logic_2026-11-01/analysis/PROBABILITY_SIDE_PAIR_RESEARCH.md`
- `data/research/probability_side_pair_2026-10-26_30/ARCHIVE_MANIFEST.tsv`

Production remains **NO-GO**.


### 9.10 Markout, rebate, and all-YES control

A frozen-tape markout check was added to separate immediate adverse selection
from the strategy's longer-horizon residual risk. The first-leg mean markout was
positive in both corrected versions:

| version | +10m mean | +1h mean | +10m median |
|---|---:|---:|---:|
| v2 | +0.131c | +0.006c | +0.400c |
| v3 | +0.163c | +0.245c | +0.400c |

This does not validate the strategy. The entire gross edge is only **0.118c**
to **0.150c per share**, almost exactly the size of the observed +10m markout.
A small queue or latency haircut can erase it. The pickoff fraction is still
16-25%, so the absence of a negative average markout is not evidence of safe
fills.

A target-derived **30bp maker rebate** improves headline P&L but does not fix
the unresolved tail:

| version | base net | +30bp rebate | all-unresolved-loss after rebate |
|---|---:|---:|---:|
| v2 | +$12.31 | +$21.39 | **-$13.54** |
| v3 | +$7.04 | +$15.01 | **-$19.33** |

The strongest simple control is **all-YES-first** on the v3 fair-value-filtered
conditions:

| metric | value |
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
| 50% fill + all-loss | -$4.41 |
| +30bp rebate | +$36.20 |

The all-YES control still fails the fee, confidence-interval, and concentration
gates. It is a diagnostic, not an independent strategy. The correct conclusion
is that the probability-side policy did not beat a simpler directional control;
the target's residual-selection logic has not been replicated.

Artifacts: `MARKOUT.json`, `ECONOMICS.json`, `ALL_YES_STRESS.json` in
`data/research/probability_side_pair_2026-10-26_30/`.

Production remains **NO-GO**.


### 9.11 Conversion-aware inventory research: rejected candidate

The next study decoded the missing conversion primitive and tested whether the
target's conversion shape creates an executable edge. The full local activity-
window population contains **19,474 unique CONVERSION transactions / 3,249
events**; all **19,474 / 19,474** were decoded from persisted Polygon calldata.
The frozen 10/14–22 sample contains **3,616 / 3,616** decoded transactions
across 490 events. A 10/22–25 receipt audit covers **893 / 893** conversions:
every receipt succeeded, every transaction emitted exactly one
`PositionsConverted` log, and `amountOut == amount`; all 152 sampled event
markets have `feeBips=0`.

On the 431-event 10/14–21 policy panel:

- **3,581** conversion contexts; 3,349 are `k=2` (93.5%);
- **3,581 / 3,581** conversion bits are inside the target's traded bucket set;
- **3,581 / 3,581** have enough selected NO inventory before conversion;
- every post-conversion merge is on another selected bucket (100%);
- the unselected YES tail has **$0.00** settlement value in this sample;
- residual value is concentrated in selected conversion bits and selected
  non-bit buckets.

This supports **selected-bucket inventory reshaping**, not a generic tail-carry
strategy. A frozen strategy copied that shape on 10/22–25: buy NO on the
market-implied top five buckets, convert two selected NO legs, merge the other
three, and hold the unselected YES tail. It is **REJECTED**:

| metric | conversion basket | direct-pair control |
|---|---:|---:|
| eligible events | 107 | 107 |
| completed baskets | 51 | n/a |
| net P&L | **-$16.11** | **+$56.50** |
| unit edge | **-0.712c/share** | +0.765c/share |
| event 95% CI | **[-$32.59, +$1.85]** | [-$24.82, +$138.10] |
| 0.5c fee | **-$32.53** | not promoted |
| 50% fill | **-$19.61** | not promoted |

The conversion basket lost because its five NO legs cost more than the four
units of cash released by conversion + three merges, and the unselected YES
tail paid zero in every completed basket. The direct-pair control was positive
but its CI crosses zero and its top-5 event share is 62.2%; it is also not
promotable.

Detailed evidence: `data/research/conversion_inventory_2026-11-01/`.

Production remains **NO-GO**.
