# Evidence Gates

Use these gates in order. A numeric gate from an old experiment is not
automatically valid for a new population; cite the frozen protocol that owns
each threshold.

## 1. Population And Coverage

Before analyzing outcomes:

- freeze the complete target population and its manifest hash;
- separate target fill rows, target orders, transactions, and conditions;
- identify the observer-visible subset and source (activity API, pending feed,
  WebSocket, receipts, chain logs);
- report row count, tx count, condition count, coverage percentage, and
  missingness by role/side/price/time;
- compare visible vs missing distributions for selection bias.

A visible-subset PnL calculation is not full-target economics. A full-target
claim requires a denominator audit or an explicit sampling model.

## 2. Behavior Replication

Evaluate components separately before any composite score:

- action type: BUY / MERGE / CONVERSION / REDEEM;
- selected condition set and range contiguity;
- number of selected buckets `k`;
- first-leg side and size;
- entry timing relative to resolution;
- direct opposite completion and delay;
- conversion bit-set, `k`, and amount;
- merge condition and amount;
- inventory path and final balances.

Useful metrics include exact match, IoU, target coverage, precision/recall,
median absolute timing error, and inventory cosine. Always compare with simple
baselines: constant `k`, majority side, no conversion, and no filtering.

Do not infer causal side selection from an observed fill price or fill outcome.
If public data cannot identify placements, cancels, replaces, or queue position,
mark the execution path `DATA_BLOCKED` rather than inventing a proxy.

## 3. Execution Feasibility

A copyable signal must specify:

- signal timestamp and all data latencies;
- target/reference fill price;
- decision-time best ask/bid and visible depth;
- price limit and tick rounding;
- shared-depth consumption across simultaneous orders;
- fees and rounding convention;
- fill/FOK semantics and rejection reasons;
- queue or maker-fill haircut, if any;
- stale cache, receipt gaps, chain reorg, and reconnect handling.

A post-fill copy cannot recover the target's maker priority. Do not use a taker
copy result as evidence for exact maker replication.

## 4. Economics

Report at least:

- paper fills, shares, notional, and all-in fees;
- resolved-only net PnL;
- unresolved inventory cost and worst/best settlement bounds;
- number and percentage of settled conditions;
- winning/losing condition counts;
- event-cluster bootstrap interval, not only trade-level intervals;
- top-1/top-5 condition contribution;
- leave-top-N result;
- fee and slippage stress;
- capital exposure and unresolved tail.

For binary weather contracts, a conventional annualized Sharpe may be
misleading. Prefer event-level bootstrap, PBO/CPCV when a valid time-series
model is actually being selected, and explicit multiple-testing accounting.
`ml4t-deflated-sharpe` is a review lens, not a mandatory replacement for
event-level inference.

The project's 100-fill and 95%-settlement figures are reporting gates, not
entry filters or permission to tune.

## 5. Confirmation

The confirmation set must be untouched by feature choice, parameter search,
prompt iteration, and manual failure inspection. Freeze:

- code and data hashes;
- signal/execution rules;
- primary metric;
- trial count;
- stop and failure conditions.

Run once. If the protocol changes, create a new experiment; do not relabel the
same holdout as fresh confirmation.

## 6. Multiple Testing And Overfitting

Every tested variant counts, including informal sweeps, tool-driven trials, and
failed variants. Record total trials before reporting a winner. If a family of
variants was evaluated on overlapping data, use a preregistered confirmation
sample and consider multiple-testing adjustment.

PBO, CPCV, or Deflated Sharpe are useful when selecting among return-series
models. They do not rescue a flawed action-replication target or a
visible-subset denominator.
