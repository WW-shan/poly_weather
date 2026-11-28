# Public L2 admission — `06cf6618a481476185feba87add2d1e2`

## Question

Does the newest naturally completed, collector-reported clean session contain
public L2 depth and trade coverage sufficient for bounded read-only backtest
replay?

## Frozen object

The session completed naturally at `2026-11-26T22:44:34Z` with 596 registered,
ready and seen tokens, complete fee schedules, and zero gaps/reconnects/errors.
The tape, manifest, token set, universe snapshot and both audit scripts are
hash-pinned in `PREREG.json` before execution. This run does not modify or
rewrite the tape and does not touch the live collector.

## Decision gates

1. Manifest-bound replay passes all strict checks retained from the prior
   admitted-session protocol: one verified/complete/clean session, exact
   596/596 token readiness, verified manifest/snapshot/freshness, zero gaps,
   reconnects, errors, invalid events, pending drops, cap hits, time
   regressions, stale/superseded events or post-stop events.
2. Exact-scope trade coverage passes with zero missing, pending, duplicate,
   invalid or unclassified realtime and canonical taker rows.

Both must pass. No threshold is relaxed. Any failure is retained as a failed
admission.

## Boundaries

This establishes public data sufficiency only. Authenticated own-order
lifecycle, exact own queue, partial maker fills, cancel/replace, private fee
receipts, final PnL and production remain out of scope / blocked. No credential
is read and no order is signed or submitted.
