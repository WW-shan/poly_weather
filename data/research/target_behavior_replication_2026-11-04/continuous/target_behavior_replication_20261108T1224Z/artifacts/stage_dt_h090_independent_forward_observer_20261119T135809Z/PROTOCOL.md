# H-090 — Independent forward observer protocol

**Status:** RUNNING
**Production:** NO-GO
**Orders / signatures / credential reads:** 0 / 0 / 0

## Question

Can a new, non-overlapping forward sample be collected without the H-073
failure modes: post-freeze launchd restarts, missing activity keys, inclusive
window-boundary duplicates, and post-end book writes?

This is a data-collection protocol, not a PnL or live-trading protocol.

## Amendment 1 — pre-forward dedup-key correction

Before the forward interval began, the coarse six-field dedup key was replaced
with the evaluator action identity. Preserved lookback data showed distinct
fills sharing the coarse tuple. The exact old/new bytes and the lookback-only
union audit are in `AMENDMENT_1.json`, `observer.pre_amendment_1.py`, and
`PRE_FORWARD_LOOKBACK_UNION_AUDIT.json`. No forward outcome was inspected.

## Window

- Lookback start: `2026-11-12T15:05:00Z` (`1794495900`)
- Forward start: `2026-11-19T20:00:00Z` (`1795118400`)
- Frozen end: `2026-11-22T20:00:00Z` (`1795377600`)
- The forward interval is strictly after the H-073 frozen end
  `2026-11-18T20:00:00Z` (`1795032000`).

## Lifecycle controls

- The collector is started by `launcher.py` with
  `subprocess.Popen(start_new_session=True)`.
- No launchd job and no KeepAlive/restart supervisor is used.
- `OBSERVER.lock` prevents concurrent observers.
- `TERMINAL.json` is written atomically at the first terminal outcome. Any
  subsequent start is a no-op.
- The observer writes no book rows or attempts after the frozen end.
- A final activity attempt may run after the wall clock reaches the end only
  with `end=max_end_ts`; returned rows remain bounded by that timestamp.

## Activity union

The API activity windows are inclusive at both ends. The collector therefore
does not treat raw window files as a union. At close it builds
`ACTIVITY_UNION.jsonl` and `ACTIVITY_UNION_AUDIT.json`:

1. select the latest `COMPLETE` attempt per `(floor,end)` interval;
2. require one contiguous interval chain from lookback start through frozen end;
3. require every selected receipt to be complete, published, duplicate-free and
   terminal-proof complete;
4. deduplicate inclusive-boundary rows by the evaluator action identity:
   `(timestamp, type, transactionHash, conditionId, asset, side, size,
   usdcSize, eventSlug, outcome, outcomeIndex)`.  The coarse six-field tuple
   is not unique because one transaction can contain multiple fills at the
   same second; preserving those distinct rows is required;
5. retain all incomplete attempts as evidence, but do not include them in the
   union.

A failed retry does not become an interval gap if a later complete attempt for
the same interval exists. An interval with no complete attempt is a data gap.

## Post-close settle gate

Immediately after freeze, a separate settle audit must re-fetch every interval
in at least two complete passes separated by a minimum settle interval. The
deduplicated union hash must be identical across passes. The observer's own
union is not enough to authorize a one-use evaluator.

No behavior evaluator may be frozen or run until the settle audit passes. PnL,
settlement, fees, queue and live execution remain outside this collector.

## Prohibitions

- No live order signing or submission.
- No credential reads.
- No post-freeze book writes.
- No synthesis of missing activity rows.
- No outcome-based retuning.
- No launchd `submit` or `KeepAlive` for this observer.
