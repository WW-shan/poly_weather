# Public L2 admission — `d40f8e08439548d68320276488001c27`

## Pre-registered question

Does the current natural 9-shard, 882-token L2 session complete without any
transport or integrity defect and produce public depth plus trade coverage
sufficient for bounded read-only backtest replay?

## Frozen gates

1. Natural 10,800-second stop with `session_complete=true` and
   `session_clean=true`.
2. 882/882 registered, ready and seen; complete fee schedules.
3. Manifest-bound replay passes the existing 21 strict checks with zero gaps,
   reconnects, errors, invalid events, pending drops, cap hits, time
   regressions, stale/superseded events or post-stop events.
4. Exact-scope trade coverage passes with zero missing, pending, duplicate
   expected, invalid or unclassified rows.

No gate may be relaxed. The session was healthy but incomplete when this
protocol was frozen. Any failure is retained and reported as rejected.

## Boundaries

Public data only. Authenticated own-order lifecycle, exact own queue, partial
maker fills, cancel/replace and private fee receipts remain `DATA_BLOCKED`.
PnL remains `PNL_PENDING`; production remains `NO-GO`. No credential is read
and no order is signed or submitted.
