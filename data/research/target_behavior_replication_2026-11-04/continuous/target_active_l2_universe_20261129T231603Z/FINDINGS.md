# Findings

## Effect status

**Still running.** The implementation and frozen snapshot are complete. A new
24-hour session has not yet been deployed and no target-taker result exists.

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
- The replacement snapshot presently contains 13/19 of the d40/b272 missing conditions (9 highest, 4 lowest); the other six have ended. This is scope evidence, not a causal fill claim.
- Membership events are append-only; a candidate is acknowledged only after
  durable journal/shard application.
- Replay fails closed on missing/mismatched journals, final union mismatch or a
  membership event after its first shard event.

## Boundary

Private lifecycle/queue/fee receipts remain `DATA_BLOCKED`; PnL remains
`PNL_PENDING`; production remains `NO-GO`. No credentials or orders are used.

## Deployment correction

The first deployed session was invalidated because the supervisor misclassified
non-mutating, later-book-covered `superseded_deltas` as fatal. The fix keeps
these updates fully counted and visible but no longer restarts the worker; stale
mutations and receive-order regressions remain disqualifying.
