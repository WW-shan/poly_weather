# Handoff — collector integrity

- Mission: `collector_data_integrity_20261120T203321Z`
- Active goal: `01a20fea-5699-7750-8069-c684d7f2b367`
- Status: **RUNNING — exact 3-hour clean candidate live**
- Production: **NO-GO**
- Data state: **PUBLIC_VALIDATED_EXECUTION_DATA_INCOMPLETE**

## Current live state

- Launchd job `gui/501/com.polyweather.research-collector` is running one
  collector family: supervisor `62272`, recorder `62274`, sweeper `62275`,
  L2 recorder `84633`.
- Session `ee9dd64dfeaa4d1ebbfafad8cf64bdf2` started `2026-11-24T22:16:07Z`; natural 3-hour stop due
  about `2026-11-25T01:16:07Z`.
- Manifest SHA `d0f62b46c6ddd8301bb268092613207ade99f7aafeeaa09d85b7054c659f030e`;
  top-level and immutable copies match. Universe snapshot SHA
  `a20ddc6a52bc3859ae9317aac6ea4bb27ff5550d89371f626b4c3d0bdfcbc929`.
- Scope: 476 conditions / 94 weather events / 952 tokens, min vol24 501.053,
  zero under-500 rows, all highest-temperature, exact token-set equality.
- At `2026-11-25T00:25:09Z`: 952/952 ready, zero missing/gaps/reconnects/errors, zero
  server-time/large-regression/stale/skip/superseded counters. There are three
  `reconciled_stale_snapshots`; these remain audit-only and require exact
  snapshot-plus-retained-delta replay proof.

## Verified this checkpoint

- Fixed trade-coverage cycle selection: exact requested universe is filtered
  before selecting the newest valid cycle. Real ee9d audit now selects cycle 22
  at 476/476 and PASSes: 2,851/2,851 realtime, 1,467/1,467 taker, zero missing,
  pending, duplicate, invalid or unclassified rows. Commit `34a148d`.
- Fixed depth-builder quadratic overhead: `replay.summary()` was rebuilt for
  every L2 event even though the builder only needs a maintained counter.
  Regression test requires exactly one summary build. Commit `acbb3d4`.
- Final suite after fixes: **3,735 passed, 52 skipped, 0 failed** in 489.44s;
  299,663,360-byte maximum RSS; zero swaps.
  Evidence: `audits/full_suite_final_20261125T000358Z/`.
- Two bounded depth preflights were abandoned with no verdict: the first drained
  the live tape because `max_received_ts` was omitted; the second was unnecessary
  because exact final reconstruction is the admission path.
- Focused trade-coverage tests: 11 passed. Focused depth-builder tests: 37 passed.

## Next action

1. Keep `ee9d` running to the natural stop. Require 952/952 seen/ready,
   zero gaps/reconnects/errors, zero server-time/large-regression/stale/skip/
   rejected-large/repair/buffer-drop counters. Reconciled snapshots must have
   internally consistent exact proof.
2. Verify manifest copies and universe snapshot, then run manifest-bound replay.
3. Build the final scoped full-depth tape for the exact session with bounded
   receive and book windows. Require no missing depth, crossed books, identity
   mismatch, out-of-session rows, or per-fill depth omissions.
4. Rerun trade coverage against the exact frozen universe on the final tape.
5. Run the per-fill depth/fee gate on retained fills and preserve the raw fill
   log and a compact gate result.
6. Authenticated own-order lifecycle, exact own queue position, partial maker
   fills, cancels/replaces and private fee receipts remain **DATA_BLOCKED**.
   PnL remains **PNL_PENDING**. Production remains **NO-GO**.
