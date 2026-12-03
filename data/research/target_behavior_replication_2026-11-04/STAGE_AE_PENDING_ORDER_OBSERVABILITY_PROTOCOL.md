# Stage AE — Pending Target-Order Observability Protocol

- **Registered:** 2026-11-05, before the live probe starts.
- **Status:** read-only observability diagnostic; production **NO-GO**.
- **Promotion authority:** none.
- **Target:** `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- **CTF Exchange v2:** `0xe2222d279d744050d28e00520010520000310f59`

## Question

Does the public pending block expose a target-owned CTFExchange `matchOrders`
transaction early enough to know the target order, and is five-share CLOB
liquidity still executable within a one-cent adverse budget at that observation?

This follows Stage AD's conclusion that another pre-signal price/depth gate is
not justified. It tests the *observability channel*, not another strategy rule.

## Fixed data path

Poll `eth_getBlockByNumber("pending", true)` from a public Polygon RPC.

For every pending transaction whose `to` is CTFExchange v2 and whose selector
is `matchOrders` (`0x3c2b4399`):

1. decode the original taker order and every maker order;
2. retain only target-owned orders where `maker` or `signer` is the target;
3. save the raw transaction and the decoded target order(s);
4. on first observation, fetch the current CLOB book for the target token.

No order is signed, cancelled, submitted, or simulated as a fill.

## Pre-inclusion event

The first pending-block observation is timestamped with local wall clock and
records:

- local `first_seen_ts`;
- pending block number/timestamp;
- transaction hash and sender;
- target order role (`maker`/`taker`), order hash, side, token, original and
  fill amounts, signature type, signed timestamp;
- signed-age at first observation;
- token-to-YES/NO mapping from the local read-only asset index;
- pre-detection CLOB book snapshot and fetch duration.

A repeated pending block does not create a duplicate event. The key is
`transaction_hash + target_order_hash + role`.

## Copyability definition

For target BUY orders, use the same five-share and one-cent adverse budget as
Stage Z:

```text
tick = CLOB tick size (default 0.01)
executable = best_ask + tick
copyable = best_ask_size >= 5 and executable - target_price <= 0.01
```

For target SELL orders, mirror it:

```text
executable = best_bid - tick
copyable = best_bid_size >= 5 and target_price - executable <= 0.01
```

The best-level-only rule is deliberately conservative and identical in
direction to Stage Z. No deeper-level rescue, size scaling, price gate, or
role filter is added.

A pre-book observation is counted as verified only when its fetch timestamp is
earlier than the local receipt-observation timestamp. That receipt is the first
proof available to this process that inclusion occurred. A snapshot returned
after receipt is retained for diagnostics but never counted as pre-inclusion.

Block timestamps have only integer-second precision and can be stale in a
pending block. They are retained as descriptive fields
(`pre_book_before_mined`, `pending_to_block_seconds`) but are not a second hard
gate. Adding that gate would discard valid pre-inclusion observations and make
the study less executable.

Operational lead is reported two ways:

```text
pending_to_block_seconds = mined_block_timestamp - first_seen_ts
pending_to_receipt_seconds = local_receipt_observation_ts - first_seen_ts
```

The receipt-clock measure is the actionable lead because it is not inflated by
block-timestamp granularity or a stale pending-block timestamp.

## Post-inclusion paired observation

After the transaction receives a receipt:

1. require `status == 0x1`;
2. re-decode the mined transaction and verify the same target order hash;
3. decode receipt `OrderFilled` logs and require a target-owned order fill;
4. fetch the CLOB book again immediately after receipt;
5. apply the same copyability rule unchanged.

This yields paired `copyable_pre` and `copyable_post` for the same target order.
The probe also records pending-to-block lead time, signed-to-first-seen age,
book-fetch duration, tx outcome, and whether the target fill log reconciled.

## Fixed sample

- forward duration: **60 minutes**;
- polling cadence: roughly one pending-block request per second, subject to RPC
  latency;
- maximum target events: **500**;
- record every decoded target-owned order in the window, regardless of PnL,
  leg, role, or price.

If the RPC does not expose pending full transactions, the run is
`DATA_BLOCKED_PENDING_UNAVAILABLE`. If it does but no target transaction is
seen, the run is `DATA_BLOCKED_NO_TARGET_EVENTS`.

## Metrics

- pending polls, errors, unique pending transactions, decoded matchOrders;
- target event count, unique transactions/orders, role/leg/side counts;
- signed age at first observation;
- pending-to-mined-block lead time;
- book-fetch duration and missing books;
- pre/post copyability counts and paired transitions;
- receipt success, target-fill reconciliation, and duplicates;
- for target BUY, copyable rates overall and by role/leg/cheap-YES.

## Interpretation boundary

- This is a live observability measurement, not an economic backtest.
- A target order visible in a pending block is already matched in calldata;
  observing it does not prove a copy order can be accepted or filled.
- Pending data may be regional, delayed, censored, or reorged.
- No MERGE/CONVERSION alpha is assumed.
- No promotion, paper arm, or live order is authorized.
- The next experiment after Stage AE must be a separately frozen forward test
  only if the channel is observable, the lead time is usable, and the paired
  liquidity result supports it.

## Post-run completeness scan

Pending-block polling can miss a transaction if it enters and leaves the
pending block between requests. To measure that censoring, record the Polygon
head block at probe start and end, then fetch all CTFExchange `OrderFilled` logs
whose maker topic is the target over that mined range.

For each unique `(transaction_hash, target_order_hash)` fill:

- mark `PENDING_OBSERVED` if the same key was recorded by the pending probe;
- otherwise mark `PENDING_MISSED`;
- report pending coverage overall and separately by target order role.

This completeness scan is measurement only. It does not create new signals,
fill a missing pre-book, or change copyability results.
