# Target Policy Synthesis: Range Portfolio + Pair Assembly

- **Evidence base:** 2,719 target-traded conditions across 515 city-date events, 9 full 24h windows.
- **Source:** `data/research/end_horizon/target_pair_selection_9w_2026-10-27.json`.
- **Computed by:** `scripts/target_event_logic.py`.
- **Status:** descriptive historical analysis; not a forward gate.

---

## 0. Evidence hierarchy

The 9w direct-BUY file is useful but incomplete. The corrected primary
lifecycle sample is **392 events / 2,195 resolved conditions**, covering
2026-10-14 through 2026-10-21 with pre-entry and post-resolution activity
coverage. It changes four conclusions:

1. **Conversion is core, not incidental.** 85.65% of conditions have a MERGE;
   31.75% show conversion-supported merge evidence; 388/392 events contain a
   conversion. A BUY-only state machine cannot reproduce the target's inventory
   path.
2. **The target's selected ladder is strongly centered on the eventual
   winner.** The winning bucket is in the selected set in 392/392 events, versus
   a 73.0% random-contiguous expectation. This is ex-post and not causal proof,
   but it is a strong selection-layer signal.
3. **The 65w sparse sample can reverse a continuous-sample sign.** NO 0.50-0.70
   is negative in the recent continuous samples but positive in the sparse 65w
   sample, where lifecycle completion is only 61.8%. Do not treat either sign
   as universal.
4. **Winner centrality is not unique evidence of weather skill.** In the
   preregistered 41-event pilot, a decision-time market-implied top-5
   contiguous range also included the eventual winner in 41/41 events. The
   target's 392/392 coverage can therefore be explained by following the
   market-implied range; the unresolved differentiator is residual selection
   and conversion, not range coverage alone.

---

## 1. The event is the portfolio, not the window

The target traded a median of **5 buckets out of 11** in a city-date event. It did not trade the whole ladder, and it did not trade isolated conditions at random.

Among 404 events with at least two distinct parseable temperature buckets:

- **385 / 404 (95.3%)** selected a contiguous temperature range;
- only **19 / 404 (4.7%)** had a gap larger than one normal bucket step;
- median selected buckets: **5**.

This is the strongest evidence so far that the target is constructing an **event-level temperature-range portfolio**, not making independent single-bucket bets.

## 2. Middle vs edges have different economics

Normalize each selected range from 0 (lowest selected bucket) to 1 (highest selected bucket). For contiguous events:

| position | YES-first | avg first price | completion | pair lock | residual | total |
|---|---:|---:|---:|---:|---:|---:|
| 0.00 | 47.4% | 0.509 | 45.9% | +115.10 | +166.92 | +282.02 |
| 0.25 | 34.4% | 0.583 | 87.4% | +237.80 | −85.18 | +152.62 |
| 0.50 | 45.6% | 0.499 | 94.3% | +614.80 | −1,084.64 | −469.84 |
| 0.75 | 39.8% | 0.537 | 92.0% | +241.83 | +59.73 | +301.56 |
| 1.00 | 56.0% | 0.427 | 56.2% | +172.42 | +280.12 | +452.54 |

This is not a uniform price-band strategy:

- **Middle buckets** have very high completion and the largest pair lock, but their residual loses money in this sample.
- **Edge buckets** complete less often and contribute less pair lock, but their residual is positive and larger.
- The overall result is a **barbell-like portfolio**: pair-lock in the middle, residual convexity at the edges.

The data do **not** prove the target intended this shape. They do show that a static “buy NO in band X” model is too coarse: the same condition can be a pair-assembly leg in the middle or a tail position at the edge.

## 3. YES-first is not a side show

Across all 2,719 conditions:

| first side | conditions | completion | pair lock | residual | total | edge |
|---|---:|---:|---:|---:|---:|---:|
| NO-first | 1,518 | 74.0% | +493.84 | +195.09 | +688.93 | +0.361c |
| YES-first | 1,201 | 75.5% | +1,124.99 | −279.49 | +845.50 | +0.562c |

YES-first contributes about **69.5%** of synthetic pair lock in this sample. A NO-only replication is structurally incomplete.

However, YES-first is not uniformly good:

- YES 0.05–0.10: +417.02 total, 85.4% completion, +171.26 pair lock;
- YES 0.10–0.20: +143.41 total, 91.7% completion;
- YES 0.30–0.50: +401.21 total, 91.5% completion;
- YES 0.50–0.70: −229.99 total, 88.7% completion.

The bad case is not “YES-first” in general; it is YES-first at the wrong price/state.

## 4. NO-first is two different businesses

NO-first is also not one strategy:

- NO 0.50–0.70: 94.9% completion, +440.31 pair lock, but −1,349.45 residual and −909.15 total.
- NO 0.80–0.90: 87.8% completion, −14.48 pair lock, +718.76 residual, +704.28 total.
- NO 0.95–1.00: 22.6% completion, −165.77 pair lock, +622.53 residual, +456.76 total.

So:

- NO 0.50–0.70 is a **pair-completion machine with a bad residual**;
- NO 0.80–0.90 is a **carry/residual trade**, not a pair-lock engine;
- NO 0.95–1.00 is mostly a low-probability completion/tail trade, not a scalable pair engine.

This is why “completion rate” alone cannot be the objective. High completion can coexist with negative total.

## 5. Pair-cost discipline is the clearest economic rule

| state | conditions | pair lock | residual | total | edge |
|---|---:|---:|---:|---:|---:|
| pair cost ≤1 | 1,399 | +3,158.31 | +492.56 | +3,650.87 | +1.733c |
| pair cost >1 | 631 | −1,539.48 | −811.41 | −2,350.89 | −2.282c |

The pair-cost cap is the strongest clean rule in the data:

- pair cost ≤1 is positive in aggregate and in pair lock;
- pair cost >1 is negative in both pair lock and residual;
- the target still has 631 conditions above 1 in this sample, so it is not a pure cap-only desk;
- a new strategy should enforce the cap for **completion**, not merely observe it ex post.

## 5.1 Conversion and merge are part of the state machine

The primary lifecycle sample shows:

| path statistic | value |
|---|---:|
| any MERGE | 1,880 / 2,195 = 85.65% |
| direct two-sided BUY | 1,678 / 2,195 = 76.45% |
| MERGE with no direct opposite BUY | 225 / 2,195 = 10.25% |
| conversion-supported lower bound | 697 / 2,195 = 31.75% |
| events with at least one conversion | 388 / 392 = 98.98% |
| median time from opposite BUY to first MERGE | 1.6 minutes |
| MERGE within 15 minutes of opposite BUY | 77.2% |

Under the NegRisk identity, conversion is value-neutral at execution but
changes which residual inventory reaches settlement. It can create the
opposite inventory needed for a merge. Therefore:

- MERGE is a capital-recycling primitive, not alpha by itself;
- CONVERSION is an inventory-reshaping primitive, not free profit;
- a strategy that only buys YES/NO and merges directly is a simplified
  approximation of the target, not a faithful replication.

## 6. Working objective function

The evidence supports a two-layer objective, not a single price-band objective:

```text
maximize E[
    pair lock
    + residual settlement value
    - inventory risk
    - capital lock-up
]
subject to:
    pair cost <= 1 for completion
    event/city/condition exposure caps
    24-48h entry window
    small order size
```

The target appears to use the middle of the selected range to generate pair lock and the edges to retain residual convexity. The relative weights are unknown.

## 7. Facts, hypotheses, unknowns

### Facts

- 95.3% of parseable events use a contiguous selected bucket range.
- 462 / 515 events contain both YES-first and NO-first legs.
- YES-first contributes about 69.5% of pair lock in the 9w sample.
- Pair cost ≤1 is strongly positive; >1 is strongly negative.
- Middle-range completion is high; edge completion is lower.
- Middle pair lock is high; edge residual is positive in this sample.
- Event-level total is concentrated: top-5 events are 48.9% of total in 9w.
- In the primary lifecycle sample, pair lock is broad-based but residual/total are tail-concentrated: top-5% events contribute 36.3% of pair lock, 386.6% of net residual, and 85.3% of total.
- 85.65% of lifecycle conditions have a MERGE; 31.75% show conversion-supported merge evidence; 388/392 events use conversion.
- The eventual winning bucket is in the selected set in 392/392 events; this is ex-post and not causal proof.

### Hypotheses

- The target is constructing a temperature-range portfolio around a market-implied or nowcast range.
- The middle is used for pair assembly; the edges are used for convex residual exposure.
- The target's residual selection may contain weather/relative-value skill, not just random leftover inventory.
- The target's first-leg side is chosen by available liquidity and pair cost, not by a fixed YES/NO preference.

### Unknowns

- How the target chooses the range boundaries.
- Whether the range is based on weather nowcast, market-implied distribution, liquidity, or inventory.
- Whether edge residual is intentional or a byproduct.
- Whether the target has queue priority or cancellation advantages.
- Whether the 9w barbell shape persists forward.

## 8. Consequences for the next strategy

The next strategy should not be:

- another static NO price band;
- a NO-only pair maker;
- a completion-maximizing strategy without residual accounting;
- a cheap-YES standalone strategy.

It should be:

1. **Event-range aware:** select a contiguous set of buckets, not isolated conditions.
2. **Two-sided first leg:** allow YES-first and NO-first.
3. **State-dependent completion:** quote the opposite leg only when pair cost ≤1 and completion probability is adequate.
4. **Middle/edge roles:** treat middle buckets as pair-lock candidates and edge buckets as residual-risk candidates, with separate budgets.
5. **Completion model:** estimate the probability of completing within the holding window from decision-time features.
6. **Residual budget:** cap edge residual by event/city/condition and report it separately.
7. **Capital velocity:** measure P&L per dollar-day and merge/buy, not just per-share edge.
8. **Event-level validation:** bootstrap city-date events, not rows or calendar windows.

## 9. Limitations

- The 9w sample is selected, not forward.
- Pair lock and residual are synthetic VWAP attribution, not a reconciled cash ledger.
- Book coverage is about 50%; completion features are incomplete.
- The target's range may be chosen with information we do not observe.
- The barbell pattern can be an outcome of this sample rather than a stable policy.
- No live/account-confirmed fill evidence exists.
