# New Strategy Design: Event-Range Pair Assembly

- **Status:** research-only pilot design, preregistered before execution.
- **Evidence base:** event-level target logic report, lifecycle agent report, external literature review.
- **Production decision:** NO-GO. This design is not a live-trading proposal.

## 1. What changed from the old approach

The old strategy defined itself by static NO price bands and calendar-window
P&L. This design defines itself by:

- a **city-date event** and a contiguous temperature range;
- **state-dependent inventory**;
- **pair-cost discipline**;
- **capital recycling**;
- **event-level residual risk**.

No price band is the primary entry rule.

## 2. Strategy state machine

### 2.1 Decision point

At **30 hours before event resolution**, for each eligible city-date event:

1. Load the event's complete bucket ladder.
2. Require at least **70%** of buckets to have a fresh book at the decision
   time (book age <= 3,600 seconds).
3. Require at least 5 buckets with valid YES mid prices.
4. Rank every contiguous 5-bucket window by the sum of its YES mid prices.
5. Select the highest-sum window.
6. If tied, prefer the window with higher minimum book coverage; then the
   lexicographically smaller starting bucket.

This is a decision-time rule. It does not use the eventual winner.

### 2.2 Quoting

For each selected condition:

- quote YES and NO passively at **best bid + 1 tick**;
- size: **5 shares per side per condition**;
- only quote while time-to-resolution is between **24 and 48 hours**;
- no weather-model fair-value veto;
- no cheap-YES standalone sleeve.

### 2.3 First leg

- accept the first fill on either side;
- maximum **5 shares** on the first side;
- record entry price, side, timestamp, and pair-cost budget.

### 2.4 Opposite leg

After the first leg fills, quote the opposite side only if:

```text
existing_side_average_cost + opposite_quote_price <= 1.00 - 0.01
```

The **1 cent** minimum pair edge is a fee/slippage buffer, not a fitted
parameter. If the condition cannot satisfy it, do not complete; hold the
first leg as residual subject to the residual cap.

### 2.5 Merge

When both YES and NO inventory exist:

- merge the matched shares immediately;
- book merge cash as capital recycling;
- keep any unmatched residual shares;
- do not treat merge itself as alpha.

### 2.6 Residual

- hold residual to settlement;
- no SELL after entry;
- no conversion in the primary pilot (see limitations);
- cap residual by condition, event, city, and total account.

## 3. Capital and risk caps

| cap | value |
|---|---:|
| total open exposure | $500 |
| city-date event | $20 |
| city | $100 |
| residual | $100 |
| conditions per event | 5 |
| side size per condition | 5 shares |
| max quotes | 200 |
| queue stress | 2x (diagnostic only) |
| leverage | none |

## 4. Primary hypothesis

> A decision-time, market-implied contiguous range with state-dependent
> pair-cost completion will produce positive net settlement P&L after residual
> losses, and will be less tail-dependent than the old static NO carry arms.

This is one hypothesis, not a parameter sweep.

## 5. What the pilot must measure

- eligible events and book coverage;
- fills and bought shares;
- direct two-sided completion;
- pair cost median and share <=1;
- merge shares / bought shares;
- residual cost and residual P&L;
- realized net P&L and unit edge;
- event-level bootstrap confidence interval;
- top-1 / top-5 / top-10 event concentration;
- markout at 10 minutes and 1 hour where available;
- data exclusions and unresolved events.

## 6. Pilot continuation rule

The pilot is **inconclusive or stop** unless all of the following hold:

- at least **30 eligible events** with >=70% book coverage;
- at least **100 accepted fills**;
- pair completion >= **50%**;
- merge / bought shares >= **15%**;
- net settlement P&L > **0**;
- top-5 event share of net P&L < **50%**.

A pass here only means the mechanism deserves a larger, conversion-aware study.
It does not mean live readiness.

## 7. Explicit limitations

1. **No conversion modeling in the primary pilot.** The target uses conversion
   in 388/392 lifecycle events; our pilot is therefore a direct-BUY
   approximation, not a full target clone.
2. **Book coverage is sparse.** Only a subset of events have >=70% ladder
   coverage at the decision time.
3. **Print-through fills.** The pilot is not a queue-accurate execution model.
   Results are an upper bound until account-confirmed fills exist.
4. **No target queue position, cancellation, or order lifecycle.**
5. **No causal weather skill.** The range selection uses market-implied prices,
   not a proprietary nowcast.
6. **Synthetic pair lock/residual attribution.** A cash ledger is not available.
7. **No live evidence.** Production remains NO-GO.

## 8. Why this is not another price-band sweep

The only frozen entry rule is the **contiguous 5-bucket market-implied range**.
Price bands are not selected by historical P&L. The pair-cost cap is a risk
constraint, not a fitted return threshold. There is no second variant in the
primary pilot.

## 9. Follow-up only if the pilot survives

1. Decode conversion index sets for the pilot events.
2. Add conversion-aware inventory and merge timing.
3. Add account-confirmed maker queue/fill calibration.
4. Run a forward paper pilot with the same state machine.
5. Only then consider a production gate.
