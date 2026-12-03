# Literature Check — Queue Position, Fill Probability, and Passive Execution

- **Date:** 2026-11-04
- **Mode:** arXiv API search; raw XML archived in `literature_queue_fill/`.
- **Purpose:** decide what a public-tape-only target replication can and cannot
  identify before running another execution backtest.
- **Production:** NO-GO.

## Queries and raw files

| query | raw file |
|---|---|
| `all:"queue-reactive"` | `literature_queue_fill/arxiv_queue_reactive.xml` |
| `all:"fill probability" AND all:"limit order"` | `literature_queue_fill/arxiv_fill_probability.xml` |
| `all:"latency" AND all:"order execution"` | `literature_queue_fill/arxiv_latency_execution.xml` |
| `all:"order flow" AND all:"adverse selection" AND all:"market making"` | `literature_queue_fill/arxiv_adverse_maker.xml` |
| `all:"prediction market" AND all:"market making"` | `literature_queue_fill/arxiv_prediction_maker.xml` |

The searches found no direct behavioral-cloning or inverse-RL study of a
Polymarket weather maker. The relevant literature is queue-reactive LOB
modeling, passive fill probability, latency/adverse selection, and prediction-
market market making.

## Most relevant papers

### arXiv:1312.0563 — The Queue-Reactive Model

Models the limit order book as interacting queues. Order arrival and
cancellation intensities depend on the current queue state. This is the
closest formal reason why public trades alone cannot identify a maker's fill
priority: the same print has different meaning depending on queue position.

### arXiv:2403.02572 — Fill Probabilities in a Limit Order Book with State-Dependent Stochastic Order Flows

Derives fill probabilities for orders at the best quotes and deeper levels.
The probabilities depend on state-dependent order flow and the queue, not only
on trade prints. The paper validates the model on real LOB data.

### arXiv:2512.05734 — KANFormer for Predicting Fill Probabilities via Survival Analysis

Predicts time-to-fill using market state **and** agent-level order actions,
including queue position. This directly supports the local conclusion that
public fills are insufficient for exact queue replication.

### arXiv:2504.00846 — The Effect of Latency on Optimal Order Execution Policy

Shows that submission latency changes both fill probability and the risk of
being adversely selected. A delayed copy cannot be treated as the same order
as the target's original fill.

### arXiv:2607.28323 — Optimal Execution with Passive Market Impact

Models passive fill intensity as decaying with quote distance from the mid and
coupled to order-flow imbalance. Quote price is important, but fill intensity
is still a model quantity, not an observed execution guarantee.

### arXiv:2610.31903 — Optimal Size in Market Making under State-Dependent Hawkes Process

Executed volume depends on quote placement, average order size, and a
state-dependent order-flow multiplier. The empirical evaluation is conditional
on realized order-flow paths. This is the same epistemic status as a
conditional target-fill replay: it can test inventory control given fills, not
prove that the fills are attainable.

### arXiv:2606.05882 — Market Informedness and Market-Maker Profitability

Separates adverse selection from price discovery. A maker's apparent spread
capture can be offset by informed flow. This is consistent with the local
target/our-fill markout gap.

### arXiv:2610.26789 — Cooperative MARL for Market Making on Prediction-Market Order Books

Uses Polymarket order-level data and identifies adverse selection, delayed
credit assignment, and missing order IDs as core problems. No reported
configuration establishes positive average held-out portfolio value.

## What this changes

1. A public-print fill model is a **capacity upper bound conditional on the
   modeled queue haircut**, not an account-confirmed fill simulation.
2. Quoting at the target's observed fill price is a valid **execution
   counterfactual**: it asks whether that price is still reachable after our
   delay. It does not establish that the target's queue position is reachable.
3. Fill probability must be reported separately from PnL. A strategy with
   better unit economics but too few fills is not a scalable replication.
4. The next experiment should isolate one execution variable at a time. The
   first controlled question is:

   > If we quote at the target's observed fill price after a fixed delay,
   > using the same public prints and a shared-capacity model, do we get a
   > similar fill path and economic sign?

5. If that fails, adding two-sided quotes or more ML is not justified by the
   public data.

## Local Stage E outcome

The controlled target-price quote replay was run after this literature check.
It failed:

- 25% shared print capture: 6,559 fills, **-$799.30**, -3.44c/share;
- 100% print-capture upper bound: 7,891 fills, **-$869.14**, -2.43c/share;
- 2026-10-22..24 extension: 849 fills, **-$50.40**, DATA_BLOCKED by fill count.

The 100% case is not executable; it is an upper-bound diagnostic. Its negative
sign means a more conservative queue model is not the only explanation for the
failure. Stage E is rejected. The next step remains order-lifecycle or
account-confirmed queue data, not another public-print-only parameter sweep.

Stage F then tested the natural two-sided static quote interpretation of the
fill-outcome model. It produced 1,360 filled quote requests and lost
**-$158.77** (-2.28c/share), with event CI **[-$0.88, -$0.10]**. Static
two-sided quoting is also rejected. This is consistent with the literature:
quote price and two-sided presence are not enough without queue position,
cancel/replace, and adverse-selection control.

Stage G added book-update cancel/replace and improved unit economics to
**-0.338c/share**, but remained negative. Stage H then added a one-lot
inventory cap and worsened the result to **-0.850c/share**. This is consistent
with the inventory-constraint literature: tighter inventory limits can reduce
revenue and force worse regret. It does not justify tuning a different cap on
the same sample. The public-print execution path is exhausted without
order-lifecycle data.

Stage I then replaced the fixed haircut with a FIFO queue-ahead model. It cut
fills from 15,522 to 4,714 and produced **-$177.15** (-0.796c/share), with event
CI **[-$1.02, +$0.14]**. A more conservative queue model did not reveal a
positive sign. This is the strongest local confirmation that public prints do
not identify the target's queue advantage.

## What does not change

- no paper/live arm;
- no claim that MERGE or CONVERSION is alpha;
- no promotion from a public-print-only backtest;
- no tuning of delay, queue haircut, size, or date filters on the current
  sample.
