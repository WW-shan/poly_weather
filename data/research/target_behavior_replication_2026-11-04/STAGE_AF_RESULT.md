# Stage AF — WebSocket Pending Target-Order Observability Result

- **Date:** 2026-11-05
- **Status:** read-only forward observability diagnostic; **NO-GO**.
- **Protocol:** `STAGE_AF_WEBSOCKET_PENDING_OBSERVABILITY_PROTOCOL.md`
- **Plan:** `docs/superpowers/plans/2026-11-05-stage-af-websocket-pending-observability.md`
- **WebSocket artifact:** `stage_af_ws_pending_order_observability_20261105T0819Z/`
- **HTTP control artifact:** `stage_af_http_control_20261105T0819Z/`
- **Comparison artifact:** `stage_af_comparison_20261105T0819Z/`
- **Production:** **NO-GO / no real money / no leverage**.
- **Orders submitted:** **0**.

## 1. Fixed experiment

Both channels ran concurrently for about 60 minutes on 2026-11-05:

- WebSocket: `eth_subscribe("newPendingTransactions", true)` against
  `wss://polygon-bor-rpc.publicnode.com`; full transaction objects required;
- HTTP control: unchanged Stage AE `eth_getBlockByNumber("pending", true)` at
  an approximately 0.25-second requested cadence;
- same target, exchange, calldata decoder, CLOB book endpoint, five-share
  best-level plus-one-tick copyability rule, and mined `OrderFilled`
  completeness scan.

The HTTP and WebSocket probes started together. The comparison used the common
mined block range `96774215..96776614`, independently re-fetched the target
`OrderFilled` logs from Polygon, and required the exact same target-order key
set in both probes.

The WebSocket received **141,653 messages**, representing **141,652 unique
pending transactions**, and decoded **8,926 unique `matchOrders` transactions**.
It ran one connection with no reconnect and no recorded errors.

## 2. Coverage

The common denominator is **310 target-owned orders**:

| channel | observed | missed | coverage | maker | taker |
|---|---:|---:|---:|---:|---:|
| HTTP pending block | 105 | 205 | **33.87%** | 95/268 | 10/42 |
| WebSocket full tx | **277** | **33** | **89.35%** | **241/268** | **36/42** |

Paired coverage:

- both channels: **104**;
- WebSocket only: **173**;
- HTTP only: **1**;
- missed by both: **32**;
- union coverage: **278/310 = 89.68%**.

WebSocket improved coverage by **+55.48 percentage points** over the same-window
HTTP control. The union adds only one order beyond WebSocket alone, so the useful
change is the WebSocket transport, not a combined polling architecture.

The previous Stage AE 60-minute HTTP run observed 74/254 = 29.1%. The fresh
control observed 105/310 = 33.9%, confirming that HTTP pending polling is
reproducibly incomplete.

## 3. Timing

| metric | HTTP control | WebSocket |
|---|---:|---:|
| signed age at first observation p50 | 28.62s | **19.75s** |
| signed age p90 | 205.47s | **171.83s** |
| first observation to local receipt p50 | 2.035s | **1.102s** |
| first observation to local receipt p90 | 6.399s | **2.271s** |
| pre-book fetch p50 | 0.900s | 0.908s |
| pre-book fetch p90 | 0.935s | 0.939s |

For the **104** orders seen by both channels, WebSocket was earlier:

- p50: **0.676s**;
- p90: **1.643s**;
- max: **2.236s**.

The WebSocket receipt watcher ran concurrently with the pre-book fetch. This
removes the optimistic bias in the sequential Stage AE loop, where the receipt
was first checked only after the pre-book request completed.

## 4. Pre-inclusion copyability

The copyability rule is unchanged: five shares, best level, one tick adverse,
one-cent maximum adverse move.

| result | HTTP control | WebSocket |
|---|---:|---:|
| events | 105 | 277 |
| verified pre-book before local receipt | 105 | **258** |
| pre-copyable | 13 (12.38%) | **43 (16.67% of verified)** |
| post-copyable | 12 (11.43%) | **45 (16.25%)** |
| pre-only | 1 | **3** |
| post-only | 0 | 2 |
| both | 12 | 40 |
| neither | 92 | 213 |
| pre-book completed after receipt | 0 | **19** |

The WebSocket-only events contain **29** pre-copyable orders. On orders seen by
both channels, WebSocket timing creates only **2** additional pre-copyable
orders. HTTP has one pre-copyable order that WebSocket missed.

By role and resolved leg for WebSocket:

| slice | events | pre-copyable | post-copyable | pre-only |
|---|---:|---:|---:|---:|
| maker | 241 | 20 | 20 | 2 |
| taker | 36 | 25 | 25 | 1 |
| YES | 123 | 12 | 12 | 1 |
| NO | 154 | 33 | 33 | 2 |

The taker cheap-YES branch remains small: **5 events**, 3 pre-copyable, 3
post-copyable, 0 pre-only, and 26.64 filled shares. It remains **DATA_BLOCKED**,
not tunable.

All **277** WebSocket target events were BUY orders. The 43 pre-copyable orders
covered 279.29 filled shares and had a median target price of **0.91**. The
three pre-only orders covered 18 shares.

## 5. Critical execution margin

For the 258 WebSocket events whose pre-book completed before the local receipt:

- detection to completed pre-book p50: **0.908s**;
- time remaining after pre-book until local receipt p50: **0.193s**;
- p90 remaining: **1.372s**;
- for the 43 pre-copyable events, p50 remaining: **0.189s**.

The REST CLOB book fetch consumes almost the entire observed pre-inclusion
window. Under this probe path, there is no credible budget for order
construction, signing, API submission, matching, and confirmation after the
book arrives.

This is a material correction to the approximate “1.1s remaining” impression
from Stage AE. The Stage AE number was measured through a sequential
pre-book-then-receipt check; the concurrent Stage AF check shows the actionable
local margin is much smaller.

## 6. Interpretation

### Supported

1. Full-transaction WebSocket subscription is a high-coverage observer of
   target settlement transactions.
2. WebSocket coverage is materially higher than HTTP pending-block polling on
   the same exact 310-order denominator.
3. WebSocket first-seen is earlier and receipt latency is lower.
4. The filter remains read-only and reconciles every observed event to the
   target receipt and `OrderFilled` log.

### Not supported

1. That this is tradable pre-inclusion alpha.
2. That copyability survives the 0.9-second REST book fetch with enough time to
   act.
3. That the three pre-only events produce positive PnL or fills.
4. That any price, role, leg, size, or PnL gate should be added.
5. That the channel authorizes paper or live trading.

The protocol decision is **`WEBSOCKET_COVERAGE_IMPROVED`**. The operational
interpretation is narrower:

**`COVERAGE_IMPROVED_BUT_REST_BOOK_LATENCY_BLOCKS_IMMEDIATE_COPY`**.

## 7. Decision and next test

The WebSocket stream is useful as a near-complete, low-latency **target-action
observer**. It is not, by itself, a pre-inclusion copy strategy.

The next valid execution test is to replace the REST book fetch with a
pre-subscribed CLOB market-data cache for a pre-declared target-token universe,
then measure:

1. cached-book coverage and freshness at WebSocket detection;
2. five-share copyability using the unchanged one-cent rule;
3. local signed-order construction latency;
4. whether any resulting order can plausibly reach CLOB before the target
   settlement receipt.

If cached books are not fresh enough or the submission path still exceeds the
observed lead, close immediate pre-inclusion copying instead of tuning gates.
The WebSocket feed should then be used only for behavioral replication and
forward state modeling, not as a claimed trading edge.

## 8. Verification

- HTTP Stage AE audit: **5,012 checks / 0 failed**.
- WebSocket Stage AE-schema audit: **13,097 checks / 0 failed**.
- Independent Stage AF comparison audit: **38 checks / 0 failed**.
- Fresh Polygon denominator re-decode matched both channel mined files and the
  saved on-chain denominator.
- Both channel SHA-256 manifests: all files OK.
- WebSocket transport evidence: 8,926 unique full exchange transactions, full
  `hash/to/input` objects, every signal transaction present, no duplicates.
- Missing pre-books: **0**; missing post-books: **0**; event errors: **0**.
- All observed events were receipt-verified and target-fill reconciled.

Production remains **NO-GO / no real money / no leverage**.
