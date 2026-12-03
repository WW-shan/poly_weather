# Stage AB — Earlier-Window Unfiltered Taker Cheap-YES Replication

- **Registered:** 2026-11-05, before the earlier window's role-aware PnL was
  computed.
- **Status:** preregistered extension; production **NO-GO**.
- **Question:** does the Stage AA result survive in the independent earlier
  `2026-10-14..2026-10-26` signal window using the identical rule?
- **Sample basis:** target order first public fill timestamp, UTC.

## Frozen signal

The signal is unchanged from Stage AA:

```text
target-owned taker order
BUY
YES
target order VWAP < 0.30
```

There is no freshness filter, outcome filter, event filter, size threshold, or
new price band. All eligible target orders in the signal window are included.

## Frozen execution and evaluation

- delays reported: **2s, 5s, 30s**; primary **5s**;
- first causal book at or after execution, max wait 300s;
- target observed shares, ask + 1 tick, 1c adverse-slippage cap;
- displayed depth shared per `(condition, side, book timestamp)`;
- select-only inventory; no MERGE or CONVERSION;
- exact-outcome union, unresolved marked at zero in net-worst;
- primary fee 0; stress fees 0.5c and 1c per share;
- existing gates only: settlement coverage >=95%, request coverage >=50%,
  fills >=100.

No parameter will be changed after seeing the earlier-window result. The
Stage AA late-window result and this earlier-window result are reported
side-by-side; a sign reversal rejects the branch.

## Source construction

A corrected public-chain order lifecycle is generated for
`2026-10-14..2026-10-26` with the existing
`scripts/target_order_lifecycle_audit.py` protocol:

- CTFExchange `OrderFilled` logs for the target maker or taker topic;
- duplicate logs deduplicated by `(tx, log_index, order_hash)`;
- target-owned taker order hash/role retained;
- target activity matched to decoded fills;
- target-taker order hashes belonging to counterparties are not treated as
  target orders;
- orders and fills hashed in the resulting package.

The earlier activity data were already captured before this registration and
were not used to select the Stage AA threshold, delay, or side.
