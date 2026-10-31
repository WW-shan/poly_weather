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
