# Frozen design — generic public-market collector

Status: accepted for implementation, 2026-12-03; amended through ADR-081 on
2026-12-08.

## Why a new app, not a whole-app port

`rust-anything analyze --whole-app` on an isolated reference tree found one
12,425-LOC Python unit. The unit mixes public transport, weather selection,
research supervision, wallet-adjacent code, and execution-adjacent research.
Its analyzer readiness is `blocked` (dynamic code, async/concurrency, shared
state, and unknown internal dependencies). Porting that unit would make the
new collector inherit the old product boundary and make a deterministic core
harder to test.

The Python collector is therefore a differential oracle and historical
evidence source, not the source of truth for the new architecture.

## Shape

One Rust crate under `rust/collector`, with a library and a CLI:

```text
profile/catalog -> append-only membership + metadata journal
                -> public REST repair / public WebSocket L2
                -> append-only session WAL (exchange + receive timestamps)
                -> deterministic book/replay core
                -> coverage evaluator
                -> multi-leg execution simulator with queue proxy
```

The network layer may fail or reconnect. The deterministic layers must produce
the same result from the same journal regardless of wall-clock timing.

## Generic domain model

- `ProfileSpec`: category/tag selectors, optional slug/question filters, polling
  intervals, shard size, the measured maximum concurrent websocket-shard
  budget, and readiness thresholds. It contains no core weather logic.
- `ShardCapacity`: the measured safe budget is
  `max_websocket_shards * shard_size`. If the active universe exceeds it, the
  collector still admits every leg and keeps the hard connection bound, but
  records the effective per-shard token count and `infeasible=true` in every
  status heartbeat and the final manifest. Coverage treats that as
  `DATA_BLOCKED`; it never silently drops legs or opens unmeasured connections.
- `MarketMetadata`: condition, event, question, active/closed/accepting state,
  end time, tick size, minimum order size, point-in-time public fee schedule,
  and every outcome leg (token id, outcome index, label). Binary markets are
  not assumed by the core.
- `MembershipEpoch`: append-only observation of newly admitted conditions with
  `observed_at_ms`, source timestamp/hash, and source reason. A later catalog
  cannot rewrite an earlier membership.
- `CatalogPollEvent`: point-in-time evidence that a complete catalog page was
  fetched, its source hash, admitted market/leg counts, quarantine/truncation
  status, and any fetch error. A poll is complete only when the page parsed
  without quarantine, was not operator-truncated, and was non-empty. Readiness
  bounds the maximum gap between complete polls rather than requiring every
  individual poll to succeed.
- `JournalRecord`: sequence, session, shard/generation, exchange timestamp,
  local receive timestamp, payload, and a deterministic record hash.
- `BookSnapshot` / `BookDelta`: complete aggregated L2 depth, not only touch.
- `PublicTrade`: public print with token, price, size, aggressor side, exchange
  timestamp, receive timestamp, source identity, and optional public trade
  identity. The canonical backtest tape is the condition-scoped public Data API
  `takerOnly=true` view; the public WebSocket `last_trade_price` stream is kept
  as a separate real-time signal and is never double-counted in execution.
- `LifecycleEvent` / `SettlementEvent`: public market state transition and exact
  UMA-resolved settlement. Gamma `closedTime` must be present and the resolved
  outcome vector must contain exactly one `1` and only `0` for the other legs.
  `endDate`, titles, last price, and partial price vectors are never used to
  infer a winner.
- `Gap` / `Reconnect` / `RestRepair`: explicit continuity evidence. A replay
  never carries a stale book across a gap. A `Gap` preserves expected/observed
  exchange sequence and exchange time so replay can require a full snapshot at
  or beyond the sequence repair floor.

## Replay semantics

- Default replay clock is local receive time, because that is the information
  available to a causal strategy at that instant.
- PIT-safe replay is receive-clock only. Exchange time is retained and used
  for latency, out-of-order diagnostics, and diagnostic event-time views. A
  separate `--clock exchange` mode is always non-PIT diagnostic output and can
  never satisfy replay, readiness, arbitrary-leg, or MM evidence gates.
- Records are ordered by `(received_at_ms, sequence)`.
- Membership is evaluated at the record's receive time. Future catalog epochs
  are never used to admit an earlier event. The membership epoch's
  `observed_at_ms` is captured after the catalog fetch and required public
  metadata enrichment complete, not at request start, so replay cannot backdate
  admission by the network duration. Its session, schema, sequence,
  record-observation bound, duplicate conditions, and exact changed-market
  payload are validated atomically.
- Coverage and replay share lifecycle ordering: an older or equal-time
  `Active` cannot reopen a terminal boundary, an exact settlement is
  permanently terminal, and a post-close book event cannot erase in-window
  unusability or inflate ready time.
- A delta before a snapshot, a sequence gap, a generation change, or an
  invalidation leaves the token not ready. REST repair must produce a fresh
  snapshot before the token becomes executable again.
- The public market channel currently supplies no exchange sequence number.
  The collector persists its optional per-token hash and BBO, checks every
  reconstructed touch against the exchange BBO, and performs a full-depth REST
  reconciliation on a bounded interval. It also runs a point-in-time REST
  anchor before consuming the first websocket frame on each new shard, because
  the real `book` frame omits `last_trade_price`, `neg_risk`, `version`, and
  sometimes minimum size. A tick-size, minimum-size, or neg-risk change
  requires a later verified snapshot or delta. These are continuity bounds, not a claim that every
  exchange update was observed.
- Full aggregated depth is retained in memory and in the journal. No display
  truncation is used by execution simulation.

## Public trade acquisition

- Data API `/v2/trades?condition=<condition>&takerOnly=true` is swept per
  condition with opaque cursor pagination. The collector keeps a per-condition
  exchange-time checkpoint plus an overlap window, so a new sweep resumes
  without dropping same-millisecond boundary trades.
- A rolling sweep visits every currently admitted condition at a configurable
  request rate and concurrency. Each pass appends a `TradeSweep` record with
  condition/success/failure/page/invalid-row counts and `complete` only when
  every condition succeeded with no malformed row.
- `takerOnly=false` is deliberately not used as the canonical tape: it returns
  both participant sides of the same economic print and would double-consume
  visible queue in the simulator.
- The real-time WebSocket trade is persisted with `source=clob_ws` for
  observability. Execution consumes only `source=data_api` prints.

## Execution model

`queue_model = public_l2_touch_conservative_v1`:

1. At quote arrival, queue ahead is the visible aggregated size at the order's
   own price only; better-price levels are not added to the same-price queue.
2. A hypothetical resting order is eligible only after an opposing public
   trade at or through the quote price consumes that same-price queue.
3. The fill fraction is explicit (`participation`), and every fill is marked
   `own_fill_exact = false` because public L2 has no private order id.
4. Arrival latency is applied before the order can be filled.
5. Cancel/replace removes only the simulated order; it never mutates exchange
   state.
6. Fees use the point-in-time public schedule:
   `size * rate * (price * (1 - price)) ^ exponent`, rounded to 1e-5 for the
   documented fee quantum. A missing schedule is unknown, never zero.
7. Partial fills update multi-leg inventory by token. Settlement is booked only
   when an exact public resolution timestamp is known. Otherwise inventory is
   unresolved and the result is `PNL_PENDING`.
8. A reconstructed touch that disagrees with the exchange BBO sets
   `repair_required`; the simulator refuses to submit or fill that token until
   the next full-depth REST snapshot clears the flag.
9. Single-leg and multi-leg execution replay stream the journal in receive
   order, require a validated membership epoch for every target leg, and keep
   only admitted target books and the target condition's exact settlement.
   The `simulate-portfolio` command applies the same queue model across
   repeated `<token>:<buy|sell>:<price>:<size>` orders and reports per-token
   inventory plus any remaining open orders and `execution_complete=false`.
   Orders may schedule an absolute receive-time cancel or cancel/replace; a
   replace revalidates every submit gate and both scheduled actions run even
   if no public trade arrives. `ExecutionReport` also reports
   `settlement_events`, `settled_positions`, and `portfolio_complete`;
   `portfolio_complete` requires zero unresolved positions and at least one
   non-zero leg cleared by an exact public settlement, not just
   `execution_complete`. Marketable orders that would cross the public touch
   are rejected because this model only simulates resting maker fills.

The simulator is a counterfactual research tool. It must not claim an exact own
fill, exact queue position, or realized PnL.

## Data readiness policy

The policy is configurable and emitted with every report. Defaults are chosen
to cover multiple weekly market cycles, not as a claim that a fixed number of
days creates profitability.

Pilot (`pilot`):
- at least 24 hours of continuous session time;
- every admitted leg has a full-depth book present at least 99.5% of its active
  leg-time; this is a data-presence measure, while `repair_required` touch
  mismatches and stale/idempotent deltas are reported separately;
- all membership changes are append-only and time-ordered;
- zero unresolved gap segments longer than 5 minutes;
  the longest segment, not the sum of many short outages, is the gate;
- continuity is proven on a recognized basis: exchange sequence, or the
  verified `public_hash_bbo_resync_v1` fallback (every applied snapshot/delta
  reconstructs the exchange orderbook-summary SHA-1, BBO matches, zero hash
  mismatches, and successful full-depth REST repair). The current public
  market channel sends `sequence: null`, so the fallback is required; neither
  basis claims exact private queue/fill;
- public trade coverage >= 95% against an auditable condition-scoped public
  trade denominator, with at least one fully successful all-condition sweep;
  an operator-supplied independent count takes precedence when provided;
- 100% of admitted markets have tick size, minimum size, and an explicit fee
  schedule (or explicit `feesEnabled=false`);
- lifecycle observations are present for all observed closes;
- replay gate passes;
- websocket book-delta delivery has no negative-latency clock violations and
  meets the configured p90/60-second gates;
- the collector's sibling status/manifest records a feasible shard capacity:
  `peak_subscribed_tokens <= max_websocket_shards * shard_size`, with
  `membership_tokens` reported separately (historical membership may exceed
  the current live subscription budget);
- an exact terminal `Closed`/settlement observation may retire that
  condition's legs from live websocket subscriptions after the lifecycle
  record is durable; append-only membership and replay coverage retain them.
  Retirement is limited to affected shards, drained before replacement, and
  recorded as a `shard_rebalance` with `reason=lifecycle_retire`;
- storage metrics include bytes, events, compression ratio, and daily growth.

Full MM backtest data (`mm_ready`):
- pilot requirements;
- at least 7 calendar days spanning at least 20 active event clusters;
- at least 500 public trades and 100 exact-settled outcome legs in the profile;
- all replay and trade-coverage gates pass;
- exact settlement timestamps for the settlement coverage being claimed;
- no unresolved gap in any leg used by the simulation;
- explicit public fee/tick/min-size history at every simulated quote time.
- touch-mismatch ratio at or below the profile threshold (default 0.5%);
  stale/idempotent deltas never create data-readiness gaps, while real
  `delta_before_snapshot`, sequence, generation, and server-time-regression
  gaps still do.

These thresholds are profile-overridable and are recorded in the report. A
session below them is `DATA_INCOMPLETE`; missing required source evidence is
`DATA_BLOCKED`. `DATA_COMPLETE`/`MM_BACKTEST_READY` is a data statement, not a
PnL or production statement.

Report provenance must be explicit about denominators. The trade-coverage
figure is derived from complete condition-scoped public trade sweeps and the
deduplicated Data API writes they produced; an operator-supplied independent
count can be passed with `--expected-trades`, and the report must say which
denominator was used. The lifecycle denominator is the set of observed public
closure/settlement evidence, not a claim that every vanished catalog row was
resolved. Post-run resolution evidence carries the exact source-journal
SHA-256 and byte count; coverage and denominator-sweep refuse a same-path
journal replacement. Coverage reports bind the profile SHA-256, and the
finalizer re-hashes the profile and journal around every scan and records the
hash of each stage artifact. These are data-audit facts, not private lifecycle
or exact exchange trade-count claims.

## Storage

- Session journals are append-only record streams with a SHA-256 hash chain.
  The live writer emits gzip level-9 members over bounded uncompressed buffers
  (256 KiB); readers concatenate members inside one file, so replay is
  identical to plain JSONL. A multi-member gzip file is supported. Coverage
  and replay can read explicitly ordered same-session segments where only the
  final part carries `SessionEnd`, with session/sequence/hash continuity
  checked across parts. `finalize_full_window.sh` and `simulate-portfolio`
  remain single-file evidence paths; a restarted process is a new session and
  must not be concatenated silently.
- A crash loses at most the current unflushed member buffer. Hash-chain and
  sequence validation still fail closed on any damaged member.
- Runtime output is separate from research reports and is never committed.
- The pilot report measures uncompressed bytes, on-disk compressed bytes,
  events, bytes/event, daily on-disk growth, and projected 7-day storage
  (the 14-day figure remains a diagnostic only).
- Retention is decided from measured compressed pilot growth; no raw tape is
  committed. `collect --min-free-gib` stops a live session before the volume is
  exhausted and records `stop_reason=disk_reserve`; no journal is silently
  pruned.
- Session finalization uses the writer's successful-append count rather than
  re-reading the journal, so stopping a multi-day session is O(1) in journal
  size.

## Explicit blocked facts

Authenticated order lifecycle, exact own queue, exact private partial fills,
cancel/replace confirmations, private fee receipts, and private resolution
timestamps remain `DATA_BLOCKED` for this public-only collector. PnL remains
`PNL_PENDING`; production remains `NO-GO`.
