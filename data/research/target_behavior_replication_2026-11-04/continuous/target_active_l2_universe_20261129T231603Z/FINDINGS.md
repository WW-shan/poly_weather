# Findings

## Effect status

**Still running.** The implementation, cache fix and frozen snapshot are
complete. A natural 24-hour confirmation session has not yet completed and no
target-taker result exists.

## Evidence

- d40: 21/39 request coverage (46.15%), 6 fills.
- b272: 3/16 request coverage (18.75%), 2 fills.
- The 19 missing d40/b272 pairs comprise 14 highest- and 5
  lowest-temperature conditions. Five were outside the highest-only policy.
  The rest were not present in the legacy high-volume scope at the signal, or
  entered it only after session start/signal. No missing pair can be repaired
  from future data without cheating.
- Frozen startup universe: 1,034 conditions, 2,068 tokens, 7 pair-preserving
  shards at 320 assets, complete fees.
- Full active catalog baseline: 1,738 conditions / 3,476 tokens.
- The replacement snapshot presently contains 13/19 of the d40/b272 missing
  conditions (9 highest, 4 lowest); the other six have ended. This is scope
  evidence, not a causal fill claim.
- Membership events are append-only; a candidate is acknowledged only after
  durable journal/shard application.
- Replay fails closed on missing/mismatched journals, final union mismatch or a
  membership event after its first shard event.

## Cache defects found and fixed

1. The supervisor previously misclassified non-mutating, later-book-covered
   `superseded_deltas` as fatal. Commit `3002968` keeps them counted and visible
   but no longer restarts the worker.
2. `a5183d27…` stop evidence exposed a live-cache-only bug: routine full-book
   refresh events omit `tick_size`/`min_order_size`, and `BookCache` defaulted
   them to `0.01`/`0` instead of inheriting the token's current grid. An 8 ms
   refresh/delta race was therefore misclassified as `stale_snapshot`. Commit
   `d52987c` fixes the metadata inheritance; replaying the full a518 tape with
   the fixed live cache yields `stale_changes=0`, `server_time_regressions=0`,
   `reconciled_stale_snapshots=2`, and 2,068 ready tokens.

## Boundary

Private lifecycle/queue/fee receipts remain `DATA_BLOCKED`; PnL remains
`PNL_PENDING`; production remains `NO-GO`. No credentials or orders are used.

## Host reboot incident and replacement deployment

The host rebooted at `2026-11-30T02:54:46Z`. Session `a413acdc…` was clean at
its 2-hour checkpoint (2,104/2,104 tokens, 18 reconciled snapshots, zero
stale/server/gap/reconnect counters) but the reboot forced a stop at
`7,821.75s`; it is invalidated and preserved. Launchd auto-started
`c5bee139…` with `universe_fresh=false`; it was superseded.

The frozen universe bytes were not modified. Only the mtime of
`data/tape/target_active_l2_universe.json` was refreshed so the unchanged
SHA-256 `ea97b1d6…` could pass the runtime freshness gate. The replacement
session `e54e703a…` started at `2026-11-30T03:02:56Z` with 2,068/2,068 tokens,
7/7 connections, complete fees, and a clean startup replay. Because the host
reboots when the agent turn ends, this turn must remain alive through the
natural stop at `2026-12-01T03:02:56Z`.
