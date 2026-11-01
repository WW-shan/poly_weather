# External Search Addendum: 2026-11-01

- **Status:** incremental literature check, not a strategy result.
- **Method:** arXiv API queries; raw XML saved under `literature/search_2026-11-01/`.
- **Purpose:** test whether the new probability-side/fair-value findings are consistent with current prediction-market research.
- **Boundary:** abstract-level review. These papers constrain design and interpretation; they do not validate our backtest.

## Queries

| query | raw file | entries |
|---|---|---:|
| prediction market + market making | `search_2026-11-01/market_making.xml` | 17 |
| combinatorial arbitrage + prediction market | `search_2026-11-01/combinatorial_arbitrage.xml` | 3 |
| favorite-longshot bias + Polymarket | `search_2026-11-01/favorite_longshot.xml` | 2 |
| adverse selection + prediction market | `search_2026-11-01/adverse_selection.xml` | 2 |
| weather + prediction market | `search_2026-11-01/weather_market.xml` | 4 |

## Most relevant new sources

### 1. Cooperative MARL market making on Polymarket order books

**arXiv:** `2610.26789` (2026-10-19)  
**Finding:** The paper reconstructs order-level Polymarket L2 data and trains market-making
agents on 417 markets. It explicitly names adverse selection, delayed credit assignment,
and the absence of individual order identities as core challenges. The redesigned agents
quote more often and lose less, but **none establishes positive average portfolio value
in held-out evaluation**.

**Implication:** Our 0.15c/share gross edge is far below what a queue/adverse-selection
model would need to survive. The fact that a much richer order-level study still fails to
establish positive held-out value is direct external support for keeping this family at
NO-GO.

### 2. Executable arbitrage and NegRisk conversion

**arXiv:** `2608.00666` (2026-08-01)  
**Finding:** Distinguishes payoff-space no-arbitrage from protocol-executable no-arbitrage.
Polymarket NegRisk exposes only the NO-to-YES conversion direction before settlement.
The authors estimate $1.12M of arbitrage profit, with $1.086M from converter-enabled
strategies and $32K from settlement-based basket formation.

**Implication:** Conversion is not a side detail. Our direct-BUY-only backtest omits the
main inventory-recycling primitive. A conversion-aware replay is required before claiming
to replicate the target's pair assembly.

### 3. Combinatorial arbitrage in Polymarket

**arXiv:** `2508.03474` (2025-08-05)  
**Finding:** Empirically identifies market-rebalancing and combinatorial arbitrage on
Polymarket and estimates roughly $40M of realized profit across the studied sample.

**Implication:** Arbitrage is real but competed away quickly. A strategy that ignores
latency, queue position, and execution duration cannot infer durable alpha from a
payoff identity alone.

### 4. Arbitrage in Polymarket NBA markets

**arXiv:** `2605.00864` (2026-04-22)  
**Finding:** Reconstructs 75M+ limit-order-book snapshots across 173 NBA games. Single-market
anomalies are rare: only seven executable in-game episodes, with a median duration of
3.6 seconds. Combinatorial opportunities are more relevant but still execution-sensitive.

**Implication:** Static backtests that assume a fill at a visible price will overstate
capturable arbitrage. Our print-through fills are an upper bound, not an executable edge.

### 5. Who aggregates information: CLOB vs AMM

**arXiv:** `2609.20017` (2026-09-17)  
**Finding:** Transaction-level evidence from a major prediction-market CLOB shows makers
profiting not from classical spread capture but from **carrying an under-priced side to
settlement** — the signature of behavioral tail demand. Competitive quotes screen informed
traders out of the book, and makers earn screening rent by carrying the residual.

**Implication:** This matches our decomposition: pair lock is thin, and the headline can be
driven by residual tail exposure. It also explains why a simple fair-value veto can fail:
the target may be harvesting tail demand and inventory rent, not predicting the winner.

### 6. Time-varying favorite-longshot bias in weather markets

**arXiv:** `2610.13593` (2026-10-09)  
**Finding:** Longshot overpricing is concentrated at distant horizons; favorite overpricing
becomes much stronger in the final 1-12 hours. Simple recalibration produces no significant
gains; the main Buy-NO pricing error is at the favorite end.

**Implication:** A fixed 5c fair-edge threshold and a fixed 24-48h entry window are too
coarse. Time-to-resolution and the favorite/longshot state must be modeled explicitly.

## What this changes

1. **Do not promote the probability-side family.** The external evidence and our own
   v2/v3 results both point to execution and residual risk dominating the small gross edge.
2. **Prioritize conversion-aware inventory.** The NegRisk converter is the missing
   primitive in our direct-BUY approximation.
3. **Model time-varying favorite/longshot state.** A single fair-edge threshold is not
   enough; the bias changes near settlement.
4. **Treat queue/adverse selection as a first-class gate.** A paper with order-level
   reconstruction still fails to establish positive held-out portfolio value; our
   print-through replay cannot be more credible than that.
5. **Keep the target's tail-carry hypothesis alive only as a research question.** The
   CLOB/AMM evidence supports behavioral tail demand, but it does not prove we can
   capture it at our latency and queue position.

## Decision

The external search reinforces the current **NO-GO**. The next experiment should be a
conversion-aware, queue-aware, new-sample study, not another price-band or fair-edge
threshold sweep on 2026-10-26..30.
