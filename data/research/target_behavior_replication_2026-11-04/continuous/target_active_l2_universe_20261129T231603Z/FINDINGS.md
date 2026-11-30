# Findings

## Effect status

**Confirmation session running; effect not yet achieved.** The point-in-time
full active temperature catalog, late-book reconciliation, stale startup guard
and one-attempt period bound are implemented and verified. The selected fresh
session is `848e85cc477c41b6864eb7e493b7e90a` (5,214 tokens, 34 lanes). The
previous 24-hour attempt `f41743491abd4409bdc8776310764aa0` was invalidated by a
late full-book merge regression after `2,111.556937` seconds; its automatic
successor `4b939c1e131b4b06b8dd8fd8514d6eb8` was inadmissible because its
immutable start boundary had `universe_fresh=false` (age `4,342.909s`). Neither
session counts as confirmation evidence.

## Baseline and PIT scope

- d40: 39 requests, 18 causal books, 46.15% request coverage, 6 fills.
- b272: 16 requests, 3 causal books, 18.75% request coverage, 2 fills.
- `PIT_AVAILABILITY_ANALYSIS.json` identifies all 19 d40/b272 missing pairs:
  14 highest and 5 lowest. They were absent from the legacy scope at the
  signal, or entered only after session start/signal. The legacy static
  volume-selected universe cannot establish pre-signal availability.
- Fresh snapshot `snapshot_20261130T103413Z_latestpit`: 2,607 active
  highest/lowest conditions, 5,214 tokens, 17 pair-preserving shards at 320
  assets. It contains 1,232 target-active conditions and 1,375 catalog-reserve
  conditions. Both counts are bound by `seen_ts=1796034875.6060338`.
- New conditions remain append-only through the 10-second catalog and
  2-second public target-activity discovery. A condition first observed after a
  signal is non-causal for that signal; no post-signal backfill is permitted.

## Invalid 24-hour attempts

`f41743491abd4409bdc8776310764aa0` started at `2026-11-30T09:13:12Z` with
4,906/4,906 ready tokens and 32/32 physical lanes. After one recovered upstream
`1001` close, a unique full `book` arrived after a newer delta for the same
token. The lane merger rejected it at its emitted per-token depth watermark
before `BookCache` could reconcile it. Stop: `09:48:24Z`; duration
`2,111.556937s`; tape SHA-256
`86d177e5920271f1e3daa564a2a74fa76c8826dc05e360e43cb063df185e78f1`.

`4b939c1e131b4b06b8dd8fd8514d6eb8` was auto-created by the old
`--max-periods` implementation because it counted only successful periods. Its
immutable start boundary is
`2026-11-30T09:48:50Z`, `universe_fresh=false`, `universe_age_seconds=4,342.909`.
Its later final manifest was rebuilt at stop with a fresh mtime and therefore
did not describe startup eligibility. Stop: `10:18:01Z`; duration
`1,751.079873s`; observed clean/complete flags do not cure the stale start.
Tape SHA-256
`f86598f8cd82d34f55847c44858a195d83746c6849e74510d8d90252c1e2031b`.

Evidence: `artifacts/INVALID_SESSIONS_20261130T103900Z.json`.

## Accepted causal and lifecycle rules

1. Per-token depth watermarks apply to `price_change` and `tick_size_change`.
   Trade prints and server errors are observation-only.
2. Full `book` snapshots bypass the emitted watermark and are passed to
   `BookCache`; the cache accepts, reconciles, or records them stale without
   inventing levels. A real same-token delta regression still fails closed.
3. A declared universe must be fresh before a start boundary is published.
   A stale startup creates no session boundary.
4. `--max-periods N` bounds period attempts, including failures. A one-period
   deployment cannot start an in-process successor.
5. Session completeness and stop-boundary freshness use the startup manifest,
   not a reconstructed final manifest.

No cache, replay, admission or target-taker threshold changed.

## Clean preflight on the new snapshot

Session `b1cb2a02753149abb2b703d086ccd083` stopped naturally after
`302.447879` seconds with:

- 5,214/5,214 registered, seen and ready tokens;
- 34/34 physical connections, two replicas per shard, 17 shards;
- complete fees, zero gaps, reconnects, lane reconnects, errors, stale changes
  or server-time regressions;
- manifest, final manifest and append-only membership journal verified;
- replay: one complete session, one clean session, zero replay gaps/anomalies.

This is supporting evidence only; its short duration cannot satisfy admission.

## Frozen confirmation design

`PREREG_20261130T104500Z.json` (SHA-256
`99be9433608eb9994e3134644d2fafab0e3dcd780924374a22bdf61aae322e01`) freezes the
new snapshot, source hashes, exact 24-hour period, one-attempt maximum, public
support workers, unchanged target-taker protocol hashes and all existing gates.
`SOURCE_HASHES_20261130T104500Z.json` binds code commit
`47d4374b99b83e6cdd8233606ab47debc9d72c46`.

## Boundary

Private lifecycle/queue/fee receipts remain `DATA_BLOCKED`; PnL remains
`PNL_PENDING`; production remains `NO-GO`. No credential has been read and no
order has been signed or submitted.
