# Stage DT / H-090 — independent forward observer

**Status:** RUNNING (boot lookback complete; waiting for forward start)
**Production:** NO-GO
**Evaluator runs:** 0
**Orders / signatures / credential reads:** 0 / 0 / 0

This is a new temporal holdout strictly after H-073. The observer uses a
detached, single-instance process with a terminal restart guard, preserves
all raw attempts, and builds a boundary-deduplicated activity union using the
same action identity as the frozen evaluator. See `PROTOCOL.md`, `PREREG.json`,
and `AMENDMENT_1.json`.

The pre-forward amendment corrected the dedup key before
`2026-11-19T20:00:00Z`. The lookback-only audit has 15/15 complete boot
windows, 46,758 raw occurrences, 46,757 deduplicated rows, one exact boundary
duplicate, and zero metadata conflicts. No forward outcome was inspected.

The two-pass settle audit is frozen in `SETTLE_PREREG.json`; the one-use
closeout sequence is implemented in `post_close.py` and must pass the settle,
book-freeze, conversion, 14/14 H-082 preflight, and evaluator-claim gates.
