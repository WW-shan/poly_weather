# External project review

Review date: 2026-10-29

Scope: recent public Polymarket and weather-market repositories, checked
against their actual source and tests rather than README claims.  The goal is
to identify engineering and research patterns that can improve this desk, and
to explicitly reject projects that only look production-ready.

## Selection criteria

A project was treated as a meaningful reference only if at least one of these
was true:

- it contains a working live order path, not only signal printing or a paper
  broker;
- it demonstrates a complete order lifecycle: submit, partial fill, cancel,
  reconnect, reconcile, merge/redeem, or shutdown;
- it contains reproducible weather data and execution research, including
  point-in-time inputs and settlement-source alignment;
- it is a current official SDK or maintained infrastructure component whose
  behavior we can verify directly.

High star counts and polished READMEs were not sufficient.  Several weather
repositories with recent commits are paper-only, hard-code fills at the quoted
price, or contain placeholder live methods.

## High-value references

### Official Polymarket Python SDK

[`Polymarket/py-sdk`](https://github.com/Polymarket/py-sdk), MIT, official.

Verified against the installed `polymarket-client==0.14.0`:

- `list_activity` is keyset-paginated and accepts `start`/`end` time bounds
  plus `full_history`; paginators expose `iter_items()` across all pages.
- Sync and async clients share request/auth/signing behavior and expose
  explicit cleanup.  Async is appropriate for a high-rate event loop, not
  required for this desk's 30-second cycle.
- User-stream subscriptions are the official wake-up mechanism.  They are not
  a replacement for authoritative REST fill reconciliation.

Adoption: this repository already uses the official SDK and treats REST
account trades as authoritative.  The pending merge/redeem recovery was
changed to query activity from the oldest pending event, so more than one page
of newer activity cannot hide an old transaction.  Tests cover that path.

### NautilusTrader Polymarket adapter

[`nautechsystems/nautilus_trader`](https://github.com/nautechsystems/nautilus_trader),
LGPL-3.0.  The Polymarket adapter is under
`crates/adapters/polymarket`.

Verified in source and tests:

- Polymarket market books have no monotonic sequence number.  Incremental
  `price_change` messages are therefore gated on an accepted `book` snapshot;
  an unsynced or invalid book must request a fresh snapshot instead of being
  updated optimistically.
- Book recovery has an explicit owner, deadline, cancellation token and retry
  classification.  A failed recovery attempt does not silently leave a
  half-synced book usable.
- Stale-book detection is based on time since the last valid update, and a
  stale book is reported separately from a book that is already recovering.
- In-flight submits and cancels have separate pending trackers.  A cancel
  received before the venue order id is known is deferred, not dropped.
- Cancel outcomes that are neither a confirmed cancel nor a confirmed
  rejection are treated as unknown and await reconciliation.  They are not
  reported as success.
- WebSocket reconnect replays subscriptions, invalidates authentication state,
  and uses bounded reconnect/backoff behavior.

Adoption: architecture reference only; no LGPL code is copied.  The current
desk uses REST snapshots and a staleness guard, so it does not need this full
book state machine today.  If we add a WebSocket order-book quoter, this is the
minimum behavior to implement before using deltas for orders:

1. accept a snapshot first;
2. reject deltas until the book is synchronized;
3. detect gaps/invalid snapshots and fetch a replacement snapshot;
4. fail closed if recovery does not complete;
5. never let a stale book drive a cancel/replace decision.

### polymm: real-money market-making post-mortem

[`kachence/polymm`](https://github.com/kachence/polymm), MIT.  The author
published the retired Python bot behind a public wallet (`b00k13`) and reports
about `$5k` net after several months.

Verified in source and the public write-up:

- separate market-book and authenticated user WebSockets;
- order state, order watcher, fill handlers and hedge monitoring;
- explicit `EDGE_LOST` cancellation when fair value moves against a resting
  quote;
- the final P&L was not a collection of guaranteed wins.  The locked
  arbitrage made about `+$8.3k`, while forced directional residual legs lost
  about `-$3.2k`.
- the post-mortem attributes most of the decay to stale fair value, adverse
  selection, expanding into markets without the same volume/edge, and being
  too slow to defend quotes.  It also documents swapped probabilities, stale
  odds from an old game, and wrong-game matching bugs.

Adoption: this is the strongest warning against treating "every leg had an
edge at quote time" as sufficient.  A maker book must measure naked residual
exposure and markout after fill, not only the edge at entry.  The current
weather desk is hold-to-settlement/merge oriented and uses a 30-second cycle,
so the right response is not to copy a sports HFT loop.  It is to keep the
fill-price and settlement parity work conservative, and to treat a 600-second
market-tape threshold as acceptable only while the strategy is not trying to
defend a fast-moving quote.

### polyfill-rs: fast client and book provenance

[`jtranq/polyfill-rs`](https://github.com/jtranq/polyfill-rs), MIT/Apache-2.0.

Verified in source, benchmarks and tests:

- CLOB V2-native Rust client with no-allocation warm paths and explicit
  benchmark methodology;
- market snapshots carry exchange timestamp and hash fields;
- book updates distinguish snapshot state from incremental deltas and expose
  sequence state to the caller;
- benchmark claims distinguish network time, parse time and cold start rather
  than presenting one aggregate number.

Adoption: no language rewrite.  The relevant lesson is data provenance: our
recorded tape currently keeps a local receive timestamp and top-of-book, while
the REST response also carries exchange `timestamp` and `hash`.  If the
recorder schema is extended, those fields should be persisted and checked
before a lower-latency WebSocket book path is trusted.  Switching the live desk
to Rust would add operational risk without evidence that weather-market edge
is latency-bound.

### Weather-specific execution and research projects

[`BallesJr/polymarket-weather-edge`](https://github.com/BallesJr/polymarket-weather-edge)
(no license declared, paper-only):

- aligns each market to its named resolution station, including non-obvious
  cases such as Paris resolving at Le Bourget rather than CDG;
- reports station METARs agreeing with resolutions about 93% of the time,
  versus about 66% for an ERA5 grid;
- limits its live rule to same-day `T+0` NO trades after finding `T+1` and
  `T+2` weak, and uses an explicit NO-price band plus a rolling city guard;
- explicitly documents that it has no live execution, no partial fills and a
  simplified fee model.

[`jampongsathorn/wxedge`](https://github.com/jampongsathorn/wxedge) (no license
declared, research/forward-test project):

- measures late-day temperature maxima and an intraday station-based edge;
- found that last-trade prices at an hour boundary were stale relative to
  executable bids/asks, and that several apparently valid signals had no
  actual fill;
- documented a critical data bug where `?asset_id=` was ignored by the public
  trades endpoint, contaminating an 80,000-row feed with other markets;
- after the fix, records source market, asset and condition provenance and
  rejects foreign assets.

[`abrahambenveniste/weather-market-making-lab`](https://github.com/abrahambenveniste/weather-market-making-lab)
(no license declared, Kalshi research):

- records point-in-time forecast vintages and exact settlement rules;
- reconstructs books from snapshots/deltas and invalidates state on sequence
  gaps;
- uses markout/queue/latency diagnostics and explicitly states that positive
  markouts are not realized profit.

Adoption: these projects confirm the existing weather research direction:
settle-source alignment, same-day observations, a conservative fill model, and
per-market data provenance are more important than adding more forecast
features.  We should not import their exact price bands or filters without
revalidating them on this repository's settled cohort.  We also should not
treat a positive markout or a last-trade backtest as proof of fillability.

## References rejected as production examples

- [`RiekertQuant/polymarket-weather-bot-poc`](https://github.com/RiekertQuant/polymarket-weather-bot-poc):
  useful weather research and tests, but `LiveBroker` is explicitly a
  `NotImplementedError`; it is a paper-only proof of concept.
- [`miladhist/polymarket-market-maker`](https://github.com/miladhist/polymarket-market-maker):
  the README claims a complete market maker, but `merge_positions` logs
  "would execute here" and returns `True`; it uses the older
  `py-clob-client` and has no live lifecycle tests.
- repositories that only print signals, backtest last-trade prices, or have a
  "live" mode without cancel/partial-fill/reconnect/redeem evidence are not
  suitable references for this desk.

## Decisions for this repository

1. Keep the official Python SDK and synchronous 30-second execution loop.
   Async/Rust/WebSocket rewriting is not justified by the weather strategy's
   holding period and would increase the live surface area.
2. Keep REST account trades authoritative and user-stream events as wake-up
   signals only.
3. Keep unknown submit/cancel/merge/redeem states fail-closed and recover them
   from activity, trades and positions before placing anything new.
4. Persist exchange book timestamp/hash if the recorder schema is extended.
   Do not consume WebSocket book deltas without snapshot gating and recovery.
5. Measure residual/naked-leg markouts and realized settlement P&L separately
   from locked-pair P&L.  A high entry edge does not prove a high realized
   edge.
6. Do not adopt a weather price band, city filter or forecast feature solely
   because another repository reports it.  Re-run it against this repository's
   point-in-time data and settled cohort.

