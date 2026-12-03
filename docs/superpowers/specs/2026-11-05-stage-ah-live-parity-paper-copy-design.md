# Stage AH — Live-Parity Cached Paper Copy Design

- **Date:** 2026-11-05
- **Status:** approved by the standing objective; research-only.
- **Production:** **NO-GO / no real money / no leverage**.
- **Predecessor:** Stage AG `CACHE_PATH_FEASIBLE_DESCRIPTIVE`.

## Intent

Stage AG proved that a pre-subscribed cache removes the REST book fetch from
the target-signal path, but it did not prove an executable fill. Stage AH asks:

> At a plausible real order-arrival time, does the live cached order book still
> contain five shares within the existing one-cent adverse bound, and what is
> the fee-aware PnL of those paper fills after settlement?

This is a direct continuation of target-address replication. It does not add a
new alpha thesis, a static range hypothesis, or a merge-only strategy.

## Goals

1. Decode every target-owned BUY order visible on the full-transaction pending
   WebSocket and reconcile it to a successful receipt plus matching mined
   `OrderFilled` event.
2. At detection, measure the actual local v2 FOK build/sign/serialize time and
   select the latest causal CLOB `/time` RTT sample.
3. Schedule a paper FOK request at:
   `local_ready_ts + rtt_seconds / 2`.
4. At the scheduled arrival, evaluate the current public CLOB cache against
   the detection-fixed limit. Require exactly five shares within that limit and
   limit minus target fill price at most one cent measured at detection.
5. Fill a paper order only when the FOK can obtain all five shares by sweeping
   visible ask levels at or below the limit. No partial paper fills.
6. Charge the documented weather taker fee at each filled price level:
   `fee = shares * 0.05 * price * (1 - price)`, rounded to five decimals.
7. Persist every signal, every paper attempt, every fill, the detection cache,
   the arrival cache, the latency trace, and the cache generation.
8. Evaluate settlement PnL only from provenance-verified outcomes. Unresolved
   fills remain explicitly unresolved; no entry row is filtered by outcome.
9. Independently audit identities, timing, FOK arithmetic, fee arithmetic,
   shadow-depth consumption, read-only boundaries, and the mined denominator.

## Non-goals

- No order submission, cancellation, merge, redeem, conversion, or live key.
- No production promotion from fill feasibility alone.
- No role, price, size, spread, city, event, or coverage filter on entry.
- No retrospective parameter search.
- No order-book impact simulation beyond deterministic visible-depth
  consumption; that limitation must be stated.
- No prediction-market model separate from the observed target signal.

## Fixed Signal Rule

- target wallet: `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`;
- signal: any target-owned BUY order decoded from the public pending
  transaction feed;
- same market token and same side as the target;
- five shares;
- FOK;
- limit = min(1, detection-time best ask + detection-time tick), fixed before
  local signing and never recomputed at arrival;
- reject if `limit - target_fill_price > 0.01`;
- no post-only, no resting state, no later retry.

Target SELL orders are recorded in the denominator but not paper-filled because
the research account has no inventory to sell. This is an inventory constraint,
not a performance filter. Stage AG observed only target BUY orders.

## Arrival Timing

- `detected_ts`: time the full pending transaction was received.
- `local_ready_ts`: after local v2 FOK construction, EIP-712 signing, and API
  JSON serialization with an ephemeral in-memory key.
- `rtt_sample`: latest successful causal `/time` request at or before the
  signal; record its age. The probe establishes an initial sample before target
  collection begins.
- primary arrival deadline:
  `local_ready_ts + rtt_seconds / 2`.
- if the event loop runs late, use the actual later read time and record
  `scheduler_lag_seconds`; never use a future cache snapshot timestamp while
  claiming the exact deadline.
- a secondary optimistic detection-time snapshot and a full-RTT diagnostic may
  be recorded, but neither changes the primary fill.

The `/time` endpoint is a latency proxy, not proof of `/order` server latency.
That limitation is part of the result.

## Cache and Fill Model

Each paper attempt stores:

- detection snapshot and cache version/generation;
- arrival snapshot and cache version/generation;
- whether the cache remained ready and its generation stayed valid;
- all visible ask levels sorted by price;
- executable limit, target price, slippage, and selected level allocations;
- required shares, visible shares within the limit, VWAP, fee, and status.

The paper order can use more than the best level. A level qualifies when
`level.price <= limit`. The function must fill the full five shares or return
`insufficient_visible_depth`.

To prevent the same displayed liquidity from filling multiple independent
paper orders, maintain a deterministic shadow consumption ledger per
`(token, price)`. Subtract all prior paper-filled shares from future visible
depth. This is conservative: it assumes our hypothetical fills never return,
while real future book updates may include replenishment.

No minimum cache age, spread, depth ratio, price, role, or size gate is added.
A missing/stale/invalid cache, generation reconnect, malformed level, or absent
RTT sample is a data-quality failure rather than a strategy filter.

## Accounting

For a filled level `(price p, shares q)`:

- notional = `sum(p*q)`;
- taker fee = `sum(round(0.05*q*p*(1-p), 5))`;
- all-in cost = notional + fee;
- if the condition outcome is known and the bought leg wins, payout = 5;
- otherwise a resolved fill pays zero;
- `net_worst = payout - all_in_cost` with unresolved payout treated as zero;
- `net_best = payout - all_in_cost` with unresolved payout treated as five.

No unresolved condition is removed. Settlement joins are separate from entry
selection and must use verified exact YES/NO outcomes only.

## Data Outputs

- `SIGNALS.jsonl` — every observed target order, reconciled or not;
- `PAPER_ORDERS.jsonl` — every BUY paper attempt and arrival book;
- `PAPER_FILLS.jsonl` — full-five-share fills only;
- `PAPER_PNL.json` — aggregate and event-level settlement accounting;
- `RECEIPTS.jsonl`, `RECEIPT_LINKS.jsonl`, `TARGET_TRANSACTIONS.jsonl`;
- `mined_target_fills.jsonl`;
- `NETWORK_RTT.jsonl`, `LOCAL_ORDER_LATENCY.jsonl`;
- `CACHE_HEALTH.jsonl`, `SIGNAL_CACHE_SNAPSHOTS.jsonl`;
- `SUMMARY.json`, `SUMMARY.md`, `SOURCE_AUDIT.json`, `SHA256SUMS`;
- `AUDIT.json` from the independent audit.

## Safety Invariants

- `orders_submitted = 0`;
- `live_account_orders_signed = 0`;
- only an ephemeral in-memory benchmark key may sign;
- no live credentials read;
- no collector stopped or restarted;
- every signal remains in the denominator;
- every manifest/source hash verifies;
- failing audit invalidates the run rather than being reinterpreted.

## Decision Labels

- `NO_TARGET_SIGNALS` / `DATA_BLOCKED`: no reconciled target orders or no valid
  cache/RTT observations.
- `PAPER_FILL_PATH_OBSERVED`: at least one reconciled BUY has a deterministic
  paper fill.
- `PAPER_FILL_PATH_NOT_OBSERVED`: reconciled BUY attempts exist but none fill.
- PnL labels are separate and never promote production:
  `PNL_PENDING`, `PNL_NEGATIVE`, `PNL_POSITIVE_EXPLORATORY`.

No coverage threshold or fill-count threshold is permitted to hide the full
sample. Sample size and settlement coverage are reported directly.

## Acceptance Evidence

The study is valid only when:

- the pure paper engine and orchestrator tests pass;
- the fresh 5-minute smoke is audited;
- the formal multi-hour read-only run completes with unchanged collector PIDs;
- the independent audit returns `ok: true`;
- all target signals reconcile exactly to the mined denominator;
- every paper fill recomputes from its stored arrival snapshot;
- all fees recompute from the documented Weather formula;
- PnL reports resolved and unresolved outcomes separately;
- source/protocol/manifest hashes verify;
- production remains NO-GO until paper PnL and live execution parity are both
  established.
