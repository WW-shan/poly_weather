# Literature Check — Conditional Action Control and Target Replication

- **Date:** 2026-11-04
- **Mode:** arXiv API, abstract-level search; raw XML archived locally.
- **Purpose:** constrain the Stage C interpretation. External papers do not prove
  a local edge and are not used to promote a strategy.
- **Production:** NO-GO.

## Queries and raw files

| query | raw file | entries |
|---|---|---:|
| `all:"market making" AND all:inventory` | `literature_action_control/arxiv_market_making_inventory.xml` | 20 |
| `all:"behavioral cloning" AND all:"market making"` | `literature_action_control/arxiv_behavioral_cloning_market_making.xml` | 0 |
| `all:"prediction market" AND all:"order flow"` | `literature_action_control/arxiv_prediction_order_flow.xml` | 8 |
| `all:Polymarket AND all:conversion` | `literature_action_control/arxiv_polymarket_conversion.xml` | 20 |

No direct behavioral-cloning or inverse-RL paper for prediction-market market
making was returned. The relevant literature is optimal market making,
inventory control, and prediction-market microstructure.

## Most relevant sources

### 1. arXiv:2610.31903 — Optimal Size in Market Making under State-Dependent Hawkes Process

- Executed volume is modeled as average order size times quote-depth demand
  times a state-dependent order-flow multiplier.
- The empirical evaluation is **conditional on realized order-flow paths** and
  distinguishes trading revenue from inventory control.
- Inventory restrictions affect the resulting placement policy.

**Implication for this project:** a conditional-on-fills replay is an
appropriate behavioral object, but it is not a PnL result. The target's BUY
stream is an execution outcome, not a policy decision that our model has
predicted.

### 2. arXiv:2610.24562 — No-Regret Revenue Maximization in Sequential Market Making Under Inventory Constraints

- Studies market making when trades arrive independently at price thresholds.
- With only trade success/failure, regret and inventory bounds are weaker; full
  order-book data improves them.
- Tighter inventory limits force a higher minimum regret.

**Implication:** the missing order lifecycle is not a cosmetic data gap. It
changes what can be identified. Stage B side and fill-arrival replication must
remain DATA_BLOCKED without submissions, cancels, replaces, and queue position.

### 3. arXiv:2606.09454 — Axiomatic Market Making

- A quoting rule maps a maker state to a bid-ask pair.
- The state includes inventory, belief, variance, trade intensity, and
  informed-trader fraction.
- The mid-quote is linear in inventory and the spread decomposes into inventory
  and adverse-selection components.

**Implication:** a static price band or fixed top-5 basket is not a credible
maker policy. Inventory and order-flow state must be explicit. This supports
the Stage C state machine and the rejection of the old static-band family.

### 4. arXiv:2607.17991 — Optimal Market Making in Prediction Markets

- Prediction-market market making is a stochastic control problem with both
  mark-to-market inventory risk and settlement risk.
- Optimal quotes depend on inventory, market belief, time to resolution, and
  risk aversion.
- A myopic instantaneous-profit benchmark is not the optimal policy.

**Implication:** the target's residual carry and settlement risk are part of
the policy, not an accounting afterthought. Stage E cannot be replaced by
pair-lock attribution.

### 5. arXiv:2607.26245 — OpenMarket

- Synchronized Polymarket/Binance corpus.
- A walk-forward logistic model over 43 microstructure features does not beat
  Polymarket's own implied probability out of sample.
- Simulated trading is negative under stated fees and slippage.

**Implication:** a generic ML side classifier is not a shortcut. Our
first-leg side model at 56.7% is consistent with the null-result literature,
not evidence of a proprietary directional edge.

### 6. arXiv:2608.00666 — Executable Arbitrage and Market Efficiency in Prediction Markets

- Distinguishes payoff-space no-arbitrage from protocol-executable no-arbitrage.
- Polymarket NegRisk exposes the NO-to-YES conversion direction before
  settlement.
- Conversion reduces capital lock-up and enables inventory recycling.

**Implication:** CONVERSION is a real protocol primitive, but it is
value-neutral at execution. The Stage C result explains *when and which bits*
the target converts; it does not turn conversion into alpha.

### 7. arXiv:2610.26789 — Cooperative MARL for Market Making on Prediction-Market Order Books

- Reconstructs order-level Polymarket data across 417 markets.
- Identifies adverse selection, delayed credit assignment, and missing
  individual order IDs as core challenges.
- None of the reported configurations establishes positive average portfolio
  value in held-out evaluation.

**Implication:** a richer model and more compute do not automatically create
held-out profitability. The Stage C behavioral pass must not be promoted to a
PnL strategy without execution evidence.

## What the literature changes locally

1. **Conditional replay is legitimate, but narrow.** It can test inventory
   control given a fill stream. It cannot identify fill arrival or side choice.
2. **Order lifecycle is a first-class blocker.** Without it, Stage B side and
   Stage D execution are DATA_BLOCKED, not “failed because the model is weak.”
3. **State must include inventory and residual risk.** Static price bands and
   fixed top-5 baskets remain closed.
4. **Generic ML side prediction is not the path.** The local 56.7% result and
   the OpenMarket null result point in the same direction.
5. **Conversion and merge are mechanisms, not alpha.** The Stage C rules
   describe inventory control; they do not establish profitability.

## What does not change

- Production remains **NO-GO**.
- No live order, paper arm, private key, leverage, commit, or push.
- No old 27-arm, target-v4, failed b250, or 120h finalist is restored.
- No PnL backtest is authorized by the Stage C exploratory pass.

## Local Stage D follow-up

The literature's execution warning is visible in the local pilot:

- target exact activity P&L on 2026-10-14..21: **+$1,449.98** (+0.47c/share);
- unfiltered taker copy with 30s delay: **-$5,796.97** (-3.16c/share);
- unfiltered maker copy with a 25% queue haircut: **-$1,101.97**
  (-4.47c/share);
- a 1c adverse-slippage filter gives an in-sample **+$346.51** (+0.77c/share),
  but the event CI crosses zero, 1c fee stress is negative, and the
  2026-10-22..24 extension is **-$139.92**.

The maker numbers use the corrected print-level fill model. Earlier maker
numbers are superseded because fills could be used before their public prints
and overlapping orders could consume the same print capacity.

This is exactly the failure mode predicted by the order-lifecycle literature:
public fills are not enough to identify queue position or fill priority.
