# Findings

## Effect status

**Ready to deploy, not yet achieved.** The point-in-time full active temperature
catalog and redundant-lane collector are implemented and verified. One clean
300-second preflight exists, but no natural 86,400-second confirmation session
has completed and no target-taker confirmation result exists.

## Baseline and PIT scope

- d40: 39 requests, 18 causal books, 46.15% request coverage, 6 fills.
- b272: 16 requests, 3 causal books, 18.75% request coverage, 2 fills.
- `PIT_AVAILABILITY_ANALYSIS.json` identifies all 19 d40/b272 missing pairs:
  14 highest and 5 lowest. They were absent from the legacy scope at the
  signal, or entered only after session start/signal. The legacy static
  volume-selected universe cannot establish pre-signal availability.
- Fresh snapshot `snapshot_20261130T083700Z_pertoken`: 2,453 active
  highest/lowest conditions, 4,906 tokens, 16 pair-preserving shards at 320
  assets. It contains 1,199 target-active conditions and 1,254 catalog-reserve
  conditions. Both counts are bound by the snapshot observation timestamp.
- New conditions remain append-only through the 10-second catalog and
  2-second public target-activity discovery. A condition first observed after a
  signal is non-causal for that signal; no post-signal backfill is permitted.

## Redundant-lane root causes fixed

1. A global shard server watermark treated timestamps from unrelated token
   books as one causal sequence. Six preflights failed after complete startup
   on 1-10 ms cross-token differences while all 4,906 tokens and 32 physical
   lanes were ready with zero gaps/reconnects.
2. The first per-token correction incorrectly let `last_trade_price` advance
   the depth watermark. Preflight `aaae4490...` failed after 113 seconds on a
   42 ms price-change versus a later trade print. Trade prints and server
   errors are observation-only and no longer participate in depth ordering.
3. The natural-period timer previously started before session confirmation.
   A 300-second preflight produced only a 278.271-second boundary. The deadline
   is now anchored at the confirmed start boundary.
4. The recorder now supports `--max-periods 1`, preventing an automatic second
   session after the intended natural stop.

The accepted rule is per-token depth causality over `book`, `price_change` and
`tick_size_change`, plus duplicate suppression, a bounded reorder window and a
cross-lane server barrier. A same-token depth regression still fails closed.
No admission threshold changed.

## Clean preflight

Session `5d95e71e554144fab54185b172b39382` completed naturally with:

- 4,906/4,906 registered, seen and ready tokens;
- 32/32 physical connections, two replicas per shard, complete fees;
- zero gaps, reconnects, lane reconnects, errors, stale changes or
  server-time regressions;
- manifest and append-only membership journal verified;
- replay: one complete session, one clean session, zero replay gaps/anomalies.

This is supporting evidence only. Its 278.271-second duration cannot satisfy
admission.

## Frozen confirmation design

`PREREG_20261130T085600Z.json` freezes the snapshot, source hashes, exact
24-hour period, one-period maximum, support workers, unchanged target-taker
protocol hashes and all existing gates. The deployment wrapper starts only
public workers and one redundant L2 session under `caffeinate`.

## Boundary

Private lifecycle/queue/fee receipts remain `DATA_BLOCKED`; PnL remains
`PNL_PENDING`; production remains `NO-GO`. No credential has been read and no
order has been signed or submitted.
