# Stage AF — WebSocket Pending Target-Order Observability Protocol

- **Registered:** 2026-11-05, before the live comparison starts.
- **Status:** read-only observability diagnostic; production **NO-GO**.
- **Promotion authority:** none.
- **Target:** `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- **CTF Exchange v2:** `0xe2222d279d744050d28e00520010520000310f59`

## Question

Does full-transaction WebSocket delivery materially improve pending target-order
coverage and timing relative to the Stage AE HTTP pending-block poll, when both
channels run concurrently and are scored on the same mined target orders?

This is the next named technical test from Stage AE. It does not add a strategy
price, depth, role, leg, size, or PnL gate.

## Fixed data path

### WebSocket experiment channel

Connect directly to:

```text
wss://polygon-bor-rpc.publicnode.com
```

Subscribe with the full-transaction form:

```json
{"jsonrpc":"2.0","id":1,"method":"eth_subscribe",
 "params":["newPendingTransactions", true]}
```

Every subscription message must contain a full transaction object with
`hash`, `to`, and `input`. A hash-only response is a channel failure, not an
empty sample. The first-seen timestamp is recorded when the local process has
decoded the subscription message.

For every transaction whose `to` is CTF Exchange v2 and whose input selector is
`matchOrders` (`0x3c2b4399`):

1. decode the original order arrays with the existing dependency-free decoder;
2. retain every target-owned order where `maker` or `signer` is the target;
3. persist the raw transaction before book enrichment;
4. fetch the current CLOB book immediately on first target event;
5. poll the receipt and fetch the post-inclusion book after the first receipt.

### Concurrent HTTP control channel

Run the Stage AE HTTP pending-block probe concurrently, unchanged:

```text
eth_getBlockByNumber("pending", true), interval 0.25s
```

The HTTP run uses the same target, exchange, decoder, five-share/one-cent
copyability rule, book endpoint, and mined-order completeness scan. It is a
same-window control, not the promotion object. Its independent Stage AE audit
must pass before comparison.

## Fixed sample

- concurrent duration: **60 minutes**;
- maximum target events per channel: **500**;
- record every target-owned order regardless of role, leg, side, price, size,
  or PnL;
- no order is signed, cancelled, submitted, or treated as filled.

## Same-denominator comparison

The two probes have slightly different block-start timing. After both stop:

1. require both completeness scans to be valid;
2. use the common mined block range
   `max(start_block + 1) .. min(end_block)`;
3. independently decode the target `OrderFilled` logs in that range;
4. require the two channels to produce the identical set of
   `(transaction_hash, target_order_hash, role)` denominator keys;
5. compute coverage, intersections, and channel-only events only against that
   common denominator.

If the denominator differs, the comparison is `DATA_BLOCKED_DENOMINATOR_MISMATCH`.

## Copyability

The rule is unchanged from Stage AE:

```text
for BUY:  executable = best_ask + one tick
for SELL: executable = best_bid - one tick
copyable = best-level depth >= 5 shares
           and adverse price movement <= 1 cent
```

Pre-inclusion book verification still requires the book fetch to complete
before the first local receipt observation. No deeper-level rescue, price gate,
role filter, size scaling, or threshold search is permitted.

## Metrics

- full-transaction WebSocket messages, unique pending transactions, reconnect
  count, subscription errors, decoded `matchOrders`, and target events;
- mined target orders over the common block range;
- WebSocket / HTTP coverage and `ws_only` / `http_only` / `both` / `missed`;
- coverage by target order role;
- signed-order age at first observation;
- first-seen delay between HTTP and WebSocket for events seen by both;
- pre-book fetch duration and missing-book counts;
- per-channel pre/post five-share copyability and paired transitions;
- pre-only events by channel and the marginal gain of WebSocket over HTTP.

## Decision boundary

- Fewer than 100 mined target orders in the common denominator:
  `DATA_BLOCKED_SAMPLE`.
- WebSocket coverage below 50% of the common denominator:
  `WEBSOCKET_COVERAGE_STILL_INCOMPLETE`, and the public pending
  pre-inclusion channel is closed for strategy work.
- WebSocket coverage at least 50%, but not higher than the concurrent HTTP
  control: `WEBSOCKET_COVERAGE_NOT_MATERIALLY_BETTER`.
- WebSocket coverage at least 50% and higher than HTTP:
  `WEBSOCKET_COVERAGE_IMPROVED`, with the exact rates and paired copyability
  reported. This still does not authorize a paper/live arm.

No outcome is a profitability result. Production remains **NO-GO / no real
money / no leverage**.
