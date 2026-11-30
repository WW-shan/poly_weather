# SUPERSEDED — session a5183d274c024d07b3711f8ec9de6816

Status: **INVALID / DO NOT ADMIT**.

- Started: `2026-11-30T00:19:30Z`
- Stopped by integrity watchdog: `2026-11-30T00:29:26Z`
- Stop boundary: `session_complete=false`, `session_clean=false`
- Boundary counters: `server_time_regressions=1`, `stale_changes=1`,
  `stale_cache_skips=1` (`stale_snapshot`), `reconciled_stale_snapshots=1`
- Registered/ready: 2,068 / 2,068; fees complete; gaps/reconnects/errors zero.
- It did not reach a natural 24-hour stop and must never be combined with a
  later session.

## Root cause (confirmed against the recorded tape)

At `1795998557.949567` (event line 388,994), a routine full-book refresh for
token `89338794369777496946825428916682661356754239967097299945228740797406031437992` arrived with exchange timestamp
`1795998557774`, eight milliseconds older than the already-applied delta at
`1795998557782`. Replaying the delta on the refresh reproduces the current
aggregate exactly, so the snapshot is an auditable no-op.

The live `BookCache.apply_book_with_reason` defaulted absent `tick_size` and
`min_order_size` fields to `0.01` / `0` instead of inheriting the token's
current grid. Initial books carry `tick_size`; all 492 later refresh books in
this tape omitted both fields. For this token the live grid was `0.001`, so
`_reconciles_stale_book` rejected the snapshot on tick mismatch and counted a
stale/server-time regression. The bug was live-cache-only: `clob_l2_replay`
already inherited the current grid.

Fixed in commit `d52987c` (`collector: preserve tick metadata across book
refreshes`). Replaying the full `a518` tape with the fixed live cache yields:

- `stale_changes=0`
- `server_time_regressions=0`
- `reconciled_stale_snapshots=2`
- `ready_tokens=2068`

Evidence: `PRE_*`, `FINAL_STARTUP_ADMISSION.json`, `STABILITY_6MIN.json`,
session tape `data/tape/l2/events_20261130_a5183d274c024d07b3711f8ec9de6816.jsonl`.
