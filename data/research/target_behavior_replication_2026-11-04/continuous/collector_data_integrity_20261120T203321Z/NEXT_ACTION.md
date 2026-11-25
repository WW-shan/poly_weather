# Next action

1. Keep `ee9dd64dfeaa4d1ebbfafad8cf64bdf2` running to its natural 3-hour stop due about
   `2026-11-25T01:16:07Z`.
   - Require 952/952 registered/ready/seen.
   - Require zero gaps, reconnects, errors, server-time regressions, large
     regressions, stale changes, stale skips, rejected large updates, repair
     tokens and buffer drops.
   - `reconciled_stale_snapshots` and `superseded_deltas` are audit-only; any
     nonzero value must retain exact snapshot-plus-delta proof.
2. Verify both manifest copies and the universe snapshot, then run
   manifest-bound replay for the exact session.
3. Build the final scoped full-depth tape with both receive and book windows
   bounded. Check both-leg identity/clocks/hash/locator, no missing depth, no
   crossed books, no out-of-session rows, and zero per-fill depth omissions.
4. Rerun `audit_trade_tape_coverage.py` against the exact frozen universe and
   retain the PASS result.
5. Run the per-fill depth/fee execution gate over retained fills from the frozen
   pair strategy. Preserve the fill log, gate result, command, hashes, and
   resource usage.
6. Authenticated own-order lifecycle evidence remains **DATA_BLOCKED**.
   PnL remains **PNL_PENDING** until matured settlement and all-in costs are
   evaluated. Production remains **NO-GO**.
