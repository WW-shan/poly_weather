# Point-in-Time Target-Active Weather L2 Universe

## Intent

Make the public CLOB L2 collector cover every currently listed and mid-session
newly listed market that the target can plausibly trade under the frozen
target-taker branch, without future information and without changing the
target-taker execution protocol.

The immediate blocker is collection scope. D40 target-taker execution had 18/39
frozen signals outside the admitted universe and 46.15% request coverage. B272
had 13/16 outside and 18.75% coverage. The missing rows were not transport
failures: five were lowest-temperature conditions never selected by the old
`highest-temperature>=500` policy, several were low-volume highest-temperature
conditions, and others were publicly listed during or after the narrow catalog
snapshot.

## Goals

1. Build a deterministic, point-in-time universe from public target activity
   observed no later than session start.
2. Include all active highest- and lowest-temperature buckets in each selected
   event, not only the bucket the target last traded.
3. Discover and add newly listed temperature conditions while the session is
   running, without reconnecting or resubscribing an existing shard.
4. Persist an append-only membership journal whose timestamps prove that every
   addition was observed after session start and before its first market event.
5. Preserve the existing full-depth, fee, generation, gap and replay contracts.
6. Produce one naturally stopped, clean, admitted session suitable for the
   unchanged target-taker protocol.

## Non-goals

- No change to the target-taker signal rule, 30-second primary delay, limit,
  size, shared-depth, fee, or fill semantics.
- No use of settlement, future prices, target future activity, or a post-hoc
  condition filter to choose the startup universe.
- No private API, credentials, order signing, order submission, maker-queue
  claim, or production promotion.
- No repair or relabeling of d40 or b272.

## PIT Universe Rule

At session start `T0`:

1. Read target public activity over `[T0 - 86400s, T0]`.
2. Keep `TRADE` rows whose `eventSlug` is a daily highest- or
   lowest-temperature event.
3. Fetch the complete active Gamma weather catalog after the activity cutoff
   and stamp it with the post-fetch observation time.
4. Include both legs of every active, accepting highest/lowest-temperature
   market in an event selected by step 2.
5. Stamp every row with the catalog's post-fetch `seen` time,
   `policy=target-active-temperature-v1`, and the exact fee/minimum metadata
   observed by that read.

The universe is a superset of the condition last traded by the target: it
includes adjacent buckets because the target can switch buckets within the same
event. The 24-hour target-event lookback is fixed before observing the session.

## Mid-Session Discovery

The L2 worker performs two read-only discovery paths:

- every 10 seconds, fetch the complete active Gamma temperature catalog and
  identify conditions whose `conditionId` was absent from the session-start
  catalog and which are now active;
- every 2 seconds, read recent public target activity and identify temperature
  conditions traded by the target that are not yet in membership.

Candidates are deduplicated by condition. A candidate is acknowledged only
after its journal and late shard are durably applied; an unacknowledged
candidate is retried on the next discovery poll. `observed_ts` is the time the
public response completed, never a pre-request timestamp. The worker records an
append-only membership event before opening a new shard. Each event contains:
`epoch`, `reason`, `observed_ts`, source timestamp/hash, condition rows, token
rows, fee schedules and assigned shard indices. A late-joining shard has a new
shard index and generation 1; existing shards are untouched.

A candidate observed after a signal is not used to claim prior availability.
The target-taker replay still requires a causal book at `signal_ts + 30s`.

## Session Layout

- Startup shards are pair-preserving, deterministic, and capped by
  `max_assets_per_shard`.
- The current 24-hour target-event set is 2,552 tokens / 1,276 conditions /
  116 events. At 320 assets per shard this is eight shards, inside the proven
  ten-shard transport envelope.
- Mid-session additions open additional append-only shards. No existing shard
  is closed, resubscribed, or reused for new tokens.
- The start manifest freezes startup membership. A final manifest freezes the
  union of startup and all membership epochs, its shard membership, and a
  content-addressed membership journal.
- The stop boundary references both the start and final manifests.

## Admission Contract

The session is admissible only if:

- natural duration reaches the preregistered period and the worker writes its
  stop boundary without an operator kill; a successor session, if any, does not
  change the selected session's evidence;
- every startup and added token is registered, seen, ready and has a complete
  point-in-time fee schedule;
- there are zero gaps, reconnects, parse/cache/persistence errors, pending
  drops, invalid transitions, crossed books, server-time regressions and
  post-stop events;
- `superseded_deltas` remain fully counted and disclosed. A superseded update
  is admissible only because the cache has proven a later full book at a server
  timestamp at or after the update already covers it; it is not a mutation,
  gap, or repair request. Stale changes and receive-order regressions are not
  admitted;
- every membership event precedes the first event of its added shard;
- replay verifies startup and final manifests plus the membership journal;
- trade coverage covers the exact final membership scope without changing the
  27-check gate.

## Execution Evaluation

After admission, the unchanged target-taker selector and replay are run on the
new session. Gates remain:

| gate | threshold |
|---|---:|
| request coverage | >= 50% |
| fills | >= 100 |
| fee schedule coverage | 100% |
| causal book/depth reconciliation | 100% |
| limit and shared-depth audit | 100% |

If fills are below 100, the verdict is `DATA_INCOMPLETE_SAMPLE`. No threshold
is relaxed and no signal is duplicated.

## Boundaries

Private own-order lifecycle, exact own queue position, partial maker fills,
cancel/replace and private fee receipts remain `DATA_BLOCKED`. PnL remains
`PNL_PENDING`. Production remains `NO-GO`. No credential is read and no order
is signed or submitted.
