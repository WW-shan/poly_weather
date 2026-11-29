# Research Status — 2026-11-29

## Backtest readiness

**PUBLIC_L2_BACKTEST_READY** for bounded read-only public L2, trade and
execution replay on the admitted session
`d40f8e08439548d68320276488001c27`.

The 4,124,171,611-byte tape was re-hashed at `2026-11-29T12:54Z` and matches
the admitted SHA-256
`66c78f7fb1b59bd6b165f5b27ac5d0140a2b7a4dc5c68cdb9a44da4584ca7bea`.
The admission evidence manifest also verifies in full.

Verified gates:

- natural session complete and clean;
- 882/882 tokens ready and seen, 441 conditions, 9 shards;
- replay 21/21 PASS;
- trade coverage 27/27 PASS with zero missing/pending/duplicate/invalid/
  unclassified rows;
- session boundary and fee gate 11/11 PASS.

Evidence:
`continuous/collector_data_integrity_20261120T203321Z/audits/backtest_readiness_d40_20261129T1256Z/READINESS.json`.

## Current collector

Session `b2723bf0687547efbc31243b1a042751` was healthy at `2026-11-29T12:54Z`:
928/928 tokens ready, 10/10 shards connected at generation 1, complete fee
schedules, zero gaps/reconnects/errors, and a fresh status file. Its expected
natural stop is `2026-11-29T14:01:06Z`.

That session is **not** a backtest input yet. It must stop naturally and pass
the same admission gates.

## Boundary

This verdict authorizes only bounded public-data replay and execution
backtests. Settlement-based PnL remains **PNL_PENDING**; authenticated own-order
lifecycle, exact own queue position, partial maker fills, cancel/replace and
private fee receipts remain **DATA_BLOCKED**; production remains **NO-GO**.

No credential was read and no order was signed or submitted.

## D40 target-taker execution result

A new frozen public-data execution run,
`target_action_confirmation_20261125T033602Z/runs/d40_taker_execution_20261129T131700Z`,
produced `39` target-owned fresh cheap-YES signals across `22` conditions.
Only `21/39` tokens were present in the admitted d40 universe; `18` signals in
`10` conditions were rejected as outside the collected universe.

The primary 30-second replay found `18` causal full-depth books, giving
`46.15%` request coverage and `6` fills (41.788519 shares; $2.290800026 buy
notional; $0.021480 public fee; 1c maximum slippage). The frozen coverage gate
is 50%, so the verdict is **DATA_INCOMPLETE_REQUEST_COVERAGE**, not a PnL or
strategy result. Independent audit: **PASS 17/17**.

The blocker is collection-universe scope, not transport or replay. A future
run needs a preregistered expanded target-active weather universe. Do not
repair the missing d40 tokens or relax the 50%/100-fill gates.

## b272 public L2 admission

Session `b2723bf0687547efbc31243b1a042751` passed final admission after
10,792.938805 seconds: `928/928` registered/ready/seen, 464 conditions, 10
shards, complete fees, zero gaps/reconnects/errors/invalid/crossed/server-time
regressions/stale/superseded. Replay is **21/21 PASS**, trade coverage is
**27/27 PASS** (realtime 3920/3920; canonical taker 1468/1468), and the fee
boundary gate is **11/11 PASS**.

Tape: 4,062,846,426 bytes / 5,146,467 rows; SHA-256
`f188f10e360b3482c4600c747efcd271a60a36c63785e639ed4d94f59a77803f`.

Evidence:
`.../audits/public_l2_admission_b272_20261129T134500Z/FINAL_ADMISSION_B272.json`.

The current successor session `9f94a106940343909ae27f9ff5a2a45c` is running
clean so far at 474/474 tokens, 5 shards, complete fees, zero
gaps/reconnects/errors; it is not admitted until its natural stop and gates.

## B272 target-taker execution

`b272_taker_execution_20261129T142500Z` produced 16 frozen target-taker signals
across 12 conditions. Only 3/16 tokens were in the admitted b272 universe; 13
signals in 9 target-active conditions were outside it. The primary 30s run had
3 causal books, 18.75% request coverage, and 2 fills. Independent audit: PASS
17/17. Verdict: **DATA_INCOMPLETE_REQUEST_COVERAGE**; this is a collection-scope
blocker, not a PnL result.

The next valid action is a preregistered expanded target-active universe. Do
not relax the 50%/100-fill gates or repair d40/b272.
