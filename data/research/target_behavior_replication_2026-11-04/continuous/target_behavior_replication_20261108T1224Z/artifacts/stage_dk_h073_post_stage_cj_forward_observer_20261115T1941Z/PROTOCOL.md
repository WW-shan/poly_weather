# H-073 — Post-Stage-CJ Forward Observer

**Status:** frozen before forward book/outcome inspection  
**Production:** NO-GO  
**Orders / signatures / credential values:** 0 / 0 / none

## Question

Can we obtain an independent forward sample of the target wallet's public
activity together with decision-time weather-market books, without reusing the
Stage CJ cohort or pretending that public fills reveal maker intent?

## Frozen window

- Stage CJ ends: `2026-11-12T15:05:00Z`
- Prior-history anchor: frozen Stage CJ activity, ending at that timestamp
- Transition boot: `2026-11-12T15:05:00Z` through `2026-11-15T20:00:00Z`
- Forward analysis window: `2026-11-15T20:00:00Z` through
  `2026-11-18T20:00:00Z`
- The forward start is strictly after Stage CJ and no forward outcome is
  inspected before the freeze.

## Streams

1. **Target activity:** contiguous public activity windows, published only with
   complete, duplicate-free, exact-bound receipts. The Stage CJ activity plus
   the transition boot is the prior-history anchor.
2. **Weather universe:** active Gamma weather events filtered to
   `highest-temperature-in-*` and `lowest-temperature-in-*` ladders. Both YES
   and NO tokens are included; no volume or spread gate is applied.
3. **Books:** full returned L2 levels for the active universe, every 300 seconds
   and after qualifying new activity. Missing or failed tokens remain explicit
   `PARTIAL`/`DATA_INCOMPLETE`; they are never synthesized.
4. **Independence:** activity and book files are separate. A book failure does
   not erase activity evidence and an activity failure does not erase books.

## Resource and process contract

- One long-lived observer process; at most one curl child at a time.
- Activity poll: 60 seconds.
- Universe refresh: 600 seconds.
- Book snapshot: 300 seconds, with an activity trigger no more than once per
  60 seconds.
- Hard stop at the frozen end or if disk < 50 GiB / process RSS > 1 GiB.
- Raw activity, universe pages, book responses, normalized snapshots and all
  failures are retained. No broad rollback or cache clean is part of this run.

## Future metrics (not evaluated at launch)

- Exact-k: final k distribution, first-30-minute set, exact match, IoU,
  target coverage, post-30-minute additions, final contiguous-ladder rate.
- Baselines: constant `k=4` and first-observed-timestamp set.
- First leg: observed side, row and same-timestamp aggregate size, and timing
  relative to the Gamma event end.
- Execution: snapshot coverage, top-of-book, visible depth, latency and
  missingness.

## Evidence boundaries

- A public fill is an outcome, not proof of intent.
- Public L2 snapshots do not identify maker placement, cancel/replace or queue
  priority. That path remains `DATA_BLOCKED`.
- Public activity does not attest final inventory or account permissions.
- This collector produces no PnL and cannot by itself promote a strategy.

## Pre-outcome amendment 1

The first boot request covering the full transition from the frozen Stage CJ
end to the analysis start hit the activity page cap and produced preserved
`.partial` files. The observer also began a forward request before the frozen
start. It was stopped before any book snapshot or outcome inspection.

`PREREG_AMENDMENT_1.json` changes only transport mechanics:

- boot history is requested in 12-hour chunks;
- every attempt has a unique filename;
- forward collection is blocked until the analysis start and a complete boot;
- no sample, metric, threshold, or economic gate changed.

## Pre-outcome amendment 2

The active temperature universe contains 4,730 tokens. At 5-minute book and
10-minute universe cadence, raw plus normalized retention would exceed the
8 GiB estimate. Before the forward start, and without any forward outcome or
promoted book snapshot, the cadence was changed to:

- activity: 60 seconds (unchanged);
- universe refresh: 3600 seconds;
- book snapshot: 900 seconds;
- activity-trigger minimum interval: 900 seconds.

This is a storage-budget change only. No measurement, population, gate, or
execution assumption changed. The pre-start book chunks from the stopped
attempt remain preserved and are not used.

## Post-start amendment 3 — bounded resume after interruption

PID 80905 received SIGTERM at `2026-11-16T18:09:12Z` during an interrupted
agent turn.  Its last complete activity endpoint was
`2026-11-16T18:08:31Z`.  The frozen end remains
`2026-11-18T20:00:00Z`.

A direct restart correctly failed the input-hash guard because the pre-close
H-084 audit had replaced the launch-time activity fetcher with the schema-v6
cursor adapter.  Rather than restore the known-bad fetcher or mutate
`observer.py`, amendment 3 introduces a small hash-bound resume wrapper that:

- verifies every original input except `fetch_activity_window`;
- binds the fixed fetcher to its exact SHA-256;
- replaces no observation logic, schedule, window or gate;
- leaves `observer.py` unchanged;
- keeps every legacy schema-v5 window subject to post-close H-084
  revalidation.

The resumed process backfills the contiguous activity gap and continues to the
same frozen end.  Book observations during the interruption are visibly absent;
they are not synthesized or backfilled.
