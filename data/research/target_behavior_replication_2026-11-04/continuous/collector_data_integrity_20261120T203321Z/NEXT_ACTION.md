# Next action

1. Keep `fe9eee954d5348ccbc82575d478ae53f` running to its natural three-hour
   stop at approximately `2026-11-28T03:17:57Z`. Do not restart it merely to
   obtain a nicer result.
2. At natural stop, require the same immutable evidence chain used for `06cf`:
   `session_complete=true`, `session_clean=true`, 666/666 registered/ready/seen,
   complete fee schedules, zero gaps/reconnects/errors/anomalies/regressions/
   stale/superseded/pending/cap/post-stop events, then strict replay and frozen
   trade coverage.
3. If `fe9` is unclean, retain the failed session and investigate its transport
   trace. Do not relax admission gates or overwrite the failed tape. The current
   `06cf` admission remains valid for bounded public replay regardless.
4. Continue requiring `DATA_BLOCKED` for private own-order lifecycle, exact own
   queue, partial maker fills, cancel/replace and private fee receipts.
5. PnL remains `PNL_PENDING`; production remains `NO-GO`. No credentials, order
   signing, or order submission.
