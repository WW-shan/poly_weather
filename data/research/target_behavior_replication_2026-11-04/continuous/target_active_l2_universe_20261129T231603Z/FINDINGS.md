# Findings

## Effect status

**Confirmation session running; effect not yet achieved.** The repaired
collector is deployed as session `1770b2dfcafa412388ae7381f89a6425`. It started
at `2026-12-02T15:57:58.651204Z` with `3,476/3,476` ready tokens across 11
shards and 22 physical lanes, complete fees, zero gaps/reconnects/errors, zero
stale changes and a fresh universe (`455.147s` age). Expected natural stop is
`2026-12-03T15:57:58.651204Z`. Admission and the unchanged target-taker
protocol remain pending.

## Baseline and PIT scope

- d40: 39 requests, 18 causal books, 46.15% request coverage, 6 fills.
- b272: 16 requests, 3 causal books, 18.75% request coverage, 2 fills.
- `PIT_AVAILABILITY_ANALYSIS.json` identifies all 19 d40/b272 missing pairs:
  14 highest and 5 lowest. They were absent from the legacy scope at the
  signal, or entered only after session start/signal. The legacy static
  volume-selected universe cannot establish pre-signal availability.
- Final frozen snapshot `snapshot_20261202T154800Z_fix`: 1,738 active
  highest/lowest conditions, 3,476 tokens, 11 pair-preserving shards at 320
  assets. It contains 737 target-active conditions and 1,001 catalog-reserve
  conditions. Both counts are bound by `seen_ts=1796226623.437079`.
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

Session `848e85cc477c41b6864eb7e493b7e90a` was invalidated after
`9,176.374606s` by a unique `price_change` from a lagging redundant lane
5,811ms behind the emitted token watermark. Session
`6080dcfa256046e8b9566e1ff3618fd4` was invalidated after `2,727.771144s`
because its outer supervisor aborted; there was no market-data failure.
Neither session counts as confirmation evidence.

## Point-in-time review

`ml4t-point-in-time` requires availability timestamps rather than event dates;
`ml4t-lookahead-bias` forbids post-signal backfill; and `ml4t-data-leakage`
separates the frozen T0 state from later observations. The
`PIT_AVAILABILITY_ANALYSIS.json` scan of `data/tape/universe_hist.jsonl` found
19 missing d40/b272 pairs: 14 highest and 5 lowest. Five were structurally
outside the old highest-only policy. The remaining highest-family pairs were
absent from legacy history at the signal or first appeared after session
start/signal, so their pre-signal availability cannot be established. The
replacement reads the complete active highest+lowest catalog plus the public
24-hour target-activity window at T0, journals later observations append-only,
and never backfills a signal that preceded first observation.

## Superseded replacement-bootstrap session

Session `71649284e9f64b5d91f7c4802e3055ae` was invalid after `1,779.226330s`.
The original startup manifest was valid and fresh, and the session had complete
fees and full token readiness. The failure was a merge-time race: a replacement
lane's bootstrap book was screened when raw data arrived, but replica reorder
let the book reach persistence only after newer surviving-lane deltas advanced
the cache watermark. `BookCache` correctly refused the stale mutation, but the
refusal still incremented the strict stale counters. The invalid evidence is
`artifacts/INVALID_SESSION_716_20261202T153105Z.json`; root-cause reproduction
is `artifacts/ROOT_CAUSE_REPLACEMENT_BOOTSTRAP_RACE_20261202T153105Z.json`.
No threshold was relaxed and this session does not count.

The repaired collector passed a `305.153863s` preflight and session
`1770b2dfcafa412388ae7381f89a6425` was deployed as the next confirmation
attempt. It was later invalidated by the independent barrier-stall defect
recorded below; no target-taker protocol ran.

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

## Clean preflight after the bootstrap fix

Session `e86d9dd2ed9648e39e30d6da7939b16f` stopped naturally after
`305.153863` seconds with:

- 3,476/3,476 registered, seen and ready tokens;
- 22 physical connections, two replicas per logical shard, 11 shards;
- complete fees, zero gaps, reconnects, lane reconnects, errors, stale changes,
  server-time regressions or replay anomalies;
- manifest, final manifest and append-only membership journal verified;
- replay: one complete session, one clean session.

This is supporting evidence only; its short duration cannot satisfy admission.

## Frozen confirmation design

`PREREG_20261202T155246Z_FINAL.json` (SHA-256
`ef23c0d67cab6053b9f085ccaaa0c4aadd7b5c6d27e44c7735b5f4c27ad9a8db`) freezes
the fresh point-in-time snapshot, 38-file source hashes, exact 24-hour period,
one-attempt maximum, public support workers, unchanged target-taker protocol
hashes and all existing gates. `SOURCE_HASHES_20261202T155246Z_FINAL.json`
(SHA-256 `03a328db1e406507593d1549a275d99386d0ea907c277f4487826995552a76e5`)
binds code commit `be65f7401f693e6f73441585a8891e54726d741b`; all files were
re-hashed with zero mismatches.

## Boundary

Private lifecycle/queue/fee receipts remain `DATA_BLOCKED`; PnL remains
`PNL_PENDING`; production remains `NO-GO`. No credential has been read and no
order has been signed or submitted.

## Invalidated stalled-barrier session

Session `1770b2dfcafa412388ae7381f89a6425` was invalidated after
`2,196.553996` seconds, before the 24-hour boundary. At
`2026-12-02T16:27:16Z` and `2026-12-02T16:30:01Z`, shards 2 and 6 recorded
`lane merge pending queue overflow` errors. The shard-wide active-lane barrier
used the minimum latest server timestamp across both replicas. When one peer
stopped advancing, the fast lane's newer rows could not pass the barrier;
pending reached `100,000`, `submit` raised `OverflowError`, and a permanent
merge error remained in stream health. A survivor stayed connected, but
`session_complete=false` and `session_clean=false` were already determined.

Evidence:
`artifacts/INVALID_SESSION_1770_20261202T163500Z.json`,
`artifacts/INVALID_SESSION_1770_STATUS_20261202T163500Z.json`, and
`artifacts/ROOT_CAUSE_LANE_BARRIER_STALL_20261202T163500Z.json`.
Tape SHA-256:
`b11fb3e769e3d26bdcd66c003d0c8fc13f213d139263124c5e5a139ef421ad80`.

The fix adds a typed `BarrierStalledError` after 30 seconds without peer
watermark advance (or a 30-second server-watermark lag), recycles only the
stalled lane, preserves the survivor's pending frames, and records a covered
`barrier_stalled_lane_recovered` continuity event. The first failing tests were
watched RED, then GREEN. Focused L2 tests: `269 passed`; full suite:
`3,843 passed, 52 skipped`. No admission or target-taker threshold changed.

