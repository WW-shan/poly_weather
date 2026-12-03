# Stage AA — Unfiltered Taker Cheap-YES Copy (Preregistered Ablation)

- **Registered:** 2026-11-05, before this branch's historical PnL was run.
- **Status:** preregistered causal ablation; production **NO-GO**.
- **Target:** `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`.
- **Question:** does the target's chain-observable taker cheap-YES branch remain
  copyable without the prior-maker freshness condition that a live observer
  cannot reconstruct cheaply and reliably?

## Frozen signal

An admitted target-owned order is eligible only when all of the following are
true at its first public fill:

```text
role == taker
order side == BUY
token leg == YES
target order VWAP < 0.30
signal date in 2026-10-27..2026-11-03 UTC
```

There is **no** prior-maker freshness filter, no event/outcome filter, no
target-size threshold beyond positive shares, and no post-result threshold
tuning.

## Frozen execution

- delay from target first fill: **2s, 5s, and 30s**, reported together;
- primary delay: **5s** (the 2s case is an optimistic lower-bound sensitivity;
  30s matches the prior Stage-T comparator);
- first causal book at or after the execution timestamp, max wait 300s;
- copied size: target observed filled shares;
- price: visible ask + 1 tick;
- max adverse slippage versus target VWAP: 1c;
- displayed ask depth is shared per `(condition, side, book timestamp)`;
- select-only inventory; MERGE and CONVERSION disabled;
- exact-outcome union, unresolved positions marked at zero in net-worst;
- primary fee 0; stress fees 0.5c and 1c per share.

No new concentration, price, size, side, or freshness gate is introduced.
The existing data-quality gates remain: settlement coverage >=95%, request
coverage >=50%, and at least 100 fills.

## Stability reporting

The fixed temporal split is:

- 2026-10-27..2026-10-30;
- 2026-10-31..2026-11-03.

Both halves, event concentration, request coverage, and fee stress will be
reported. They are evaluation evidence, not parameters to optimize.

## Decision rule

- Negative full-sample net or a CI crossing zero at zero fee: reject.
- Positive point estimate with conflicting temporal halves or CI crossing zero:
  exploratory only; do not promote to paper or live.
- A positive, stable, fee-robust branch would still require independent forward
  observation before any order submission.

## Source inputs

- orders: `stage_q_order_lifecycle_corrected_2026-10-27_11-03/orders.jsonl`
  (`sha256 2191a61330cb8e988d27e9d99b9e82db7b80d2d8e0c3630607fa0353b086d78a`);
- fills: same directory `fills.jsonl`
  (`sha256 9d35ed5364a20a38ca2d77d4bd3e829b1ba9fd825d29197db47f4b70430b86d1`);
- outcomes: `stage_t_signal_date_outcome_union_2026-10-27_11-03/outcomes_union.json`
  (`sha256 525925232e113e38b82d581e2f5245759855d4f2b924198a74ce3d97b6791dea`);
- books: `data/tape/books.jsonl` + `data/tape/books_empty.jsonl`;
- ladder metadata: `data/tape/universe.json`, `data/tape/universe_old.json`,
  `data/tape/universe_hist.jsonl`.

The chain `OrderFilled` role is part of the live-observable protocol: Stage Z
measures that role/leg/fill is visible through the public Polygon log feed.
