# Public L2 admission — `06cf6618a481476185feba87add2d1e2`

## Verdict

`PUBLIC_L2_BACKTEST_DATA_ADMITTED` for bounded read-only public-data replay.

The natural session ran from `2026-11-26T19:44:38Z` through
`2026-11-26T22:44:34Z`, stopped naturally with 596/596 registered tokens ready
and seen, complete fee schedules, and zero gaps, reconnects, errors, invalid
events, pending drops, cap hits, server-time regressions, stale changes or
superseded deltas.

## Independent gates

- Manifest-bound replay: **PASS**; one verified/complete/clean session, all
  strict checks true.
- Trade coverage: **PASS**; the frozen 298-condition universe is covered by a
  valid 490-condition superset cycle, with 1,949/1,949 scoped realtime rows and
  748/748 canonical taker rows present. Zero missing, pending, duplicate
  expected, invalid or unclassified-role rows.
- Session-boundary fee gate: **PASS**; complete fee schedules for all 596 tokens.

Hashes, commands, source hashes and every machine-readable check are retained
in this directory. No tape was rewritten and no threshold was changed.

## Boundary

Authenticated own-order lifecycle, exact own queue position, partial maker
fills, cancel/replace and private fee receipts remain **DATA_BLOCKED**. PnL
remains **PNL_PENDING**. Production remains **NO-GO**. No credential was read
and no order was signed or submitted.
