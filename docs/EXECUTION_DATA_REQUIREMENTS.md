# Execution data requirements for the weather pair replay

This is the precision audit for the current fixed strategy, not a claim that
the historical tape meets it.

## Replay clock and quotes

- Quote cycle: **30 seconds** (`pair_shadow_replay.simulate(..., cycle=30)`).
- Book freshness gate: default **900 seconds**, configurable by `--book-age`.
- A quote decision must use only a book record whose local observation time is
  at or before the cycle, and whose exchange state timestamp is recorded.
- The current REST row now records `observed_ts_ms`, `request_ts_ms`,
  `yes_book_ts_ms`, `no_book_ts_ms`, `yes_book_hash`, and `no_book_hash`.
  Legacy rows (before this schema change) have only second-resolution `ts`;
  they are not exact execution evidence.

## Maker fills

- Required: print timestamp `ts`, condition, asset, side, price, size, and
  source wallet/order provenance where available.
- The maker model needs the visible depth at the quote price *at the time our
  hypothetical order joined*, plus subsequent changes/cancels and prints.
- The public L2 stream supplies full visible levels, server timestamps, hashes,
  and reconnect/gap boundaries. The REST touch tape alone cannot prove queue
  ahead or a private order fill.
- Exact own-fill attribution requires an authenticated user stream/account
  trades with order id, trade id, asset, side, matched size, price, and finality.
  Public prints can support a bounded counterfactual, not `own fill = true`.

## Taker completion / hedges

- Current replay uses `yes_ask_sz`/`no_ask_sz` at the touch.
- A 300-share quote may sweep multiple ask levels. Accurate taker replay needs
  all ask levels through the largest intended clip, with per-level size and
  exchange timestamp.
- Partial fills must carry the exact quantity consumed at each level, not an
  assumed top-of-book size. Fees and rounding must be applied per fill.
- If depth is unavailable or the L2 session has a gap, the fill must be
  `DATA_INCOMPLETE`, not silently capped at the touch.

## Settlement

- Winner and exact resolution timestamp are separate facts.
- A settlement may only be booked when the exact timestamp is at or before the
  replay cutoff. Missing timestamps remain unresolved.
- Gamma `closedTime` is preferred; a CLOB winner without a timestamp is not
  enough to infer the resolution time. `endDate` is not a substitute.
- The latest local sidecar has 30,997 timestamped conditions and 46 settled
  conditions with no exact timestamp (`DATA_INCOMPLETE`, not zero risk).

## Data gate

A replay is not accepted merely because PnL is positive. It must pass:

- average and minimum fresh-book coverage;
- zero stale/no-book execution cost;
- every fill has a non-missing quote age within the configured limit;
- exact settlement provenance, or an explicitly labelled coarse fallback;
- L2 session continuity and depth coverage when full-depth execution is used.

The current fixed replay fails the fresh-book gate and lacks full-depth/L2
execution integration. Its reported PnL is therefore a model diagnostic, not
an executable backtest.
