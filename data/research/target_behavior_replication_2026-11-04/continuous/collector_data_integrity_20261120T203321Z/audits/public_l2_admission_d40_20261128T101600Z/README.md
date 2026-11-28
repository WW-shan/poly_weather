# Public L2 admission — `d40f8e08439548d68320276488001c27`

## Verdict

`PUBLIC_L2_BACKTEST_DATA_ADMITTED` for bounded read-only public-data replay.

The natural session ran from `2026-11-28T09:45:17Z` through
`2026-11-28T12:45:10Z` and stopped without any transport or integrity defect:

- `session_complete=true`, `session_clean=true`
- 882/882 registered, ready and seen; 441 conditions / 9 shards
- complete fee schedules; 9 shard generations all 1
- zero gaps, reconnects, errors, invalid events, pending drops, cap hits,
  server-time regressions, stale changes or superseded deltas
- 9,711 PING / 9,703 PONG

## Independent gates

- Manifest-bound replay: **PASS** — 21/21 strict checks.
- Trade coverage: **PASS** — 2,332/2,332 expected realtime rows and
  893/893 expected canonical taker rows; zero missing, pending, duplicate
  expected, invalid or unclassified rows.
- Session boundary / fee gate: **PASS**.
- Live collector checkpoint after natural stop: **PASS**.

The input tape is 4,124,171,611 bytes with SHA-256
`66c78f7fb1b59bd6b165f5b27ac5d0140a2b7a4dc5c68cdb9a44da4584ca7bea`.

## Boundary

Authenticated own-order lifecycle, exact own queue, partial maker fills,
cancel/replace and private fee receipts remain **DATA_BLOCKED**. PnL remains
**PNL_PENDING**. Production remains **NO-GO**. No credential was read and no
order was signed or submitted.
