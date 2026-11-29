# Public L2 admission — b272

## Verdict

`PUBLIC_L2_BACKTEST_DATA_ADMITTED` for bounded read-only public-data replay.

- Natural session: `2026-11-29T11:01:06.895935Z` through `2026-11-29T14:00:59.834740Z`
- `928/928` registered/ready/seen; `464` conditions; `10` shards
- complete fee schedules; all shard generations `1`
- zero gaps/reconnects/errors/invalid/crossed/pending-drop/cap-hit/server-time-regression/stale/superseded
- Replay: **21/21 PASS**
- Trade coverage: **27/27 PASS**; realtime 3920/3920, canonical taker 1468/1468; zero missing/pending/duplicate/invalid/unclassified
- Tape: 4,062,846,426 bytes / 5,146,467 rows
  SHA-256 `f188f10e360b3482c4600c747efcd271a60a36c63785e639ed4d94f59a77803f`

## Boundary

Authenticated own-order lifecycle, exact own queue, partial maker fills,
cancel/replace and private fee receipts remain `DATA_BLOCKED`; PnL remains
`PNL_PENDING`; production remains `NO-GO`. No credential was read and no order
was signed or submitted.
