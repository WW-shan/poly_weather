# D40 Target-Taker Execution — Phase 5

- **Status:** `DATA_INCOMPLETE_REQUEST_COVERAGE`
- **Production:** **NO-GO**
- **Orders submitted / signed:** 0 / 0
- **Independent audit:** **PASS** (17/17 checks)

## Input

- Session: `d40f8e08439548d68320276488001c27`
- Natural window: `2026-11-28T09:45:17Z` through `2026-11-28T12:45:10Z`
- d40 tape SHA-256:
  `66c78f7fb1b59bd6b165f5b27ac5d0140a2b7a4dc5c68cdb9a44da4584ca7bea`
- Exact-window target activity: 734 rows, 2 pages, cursor exhausted, zero errors.
- Public on-chain lifecycle: 530 target orders / 575 mapped fills; zero unmapped.

## Signal result

- target-owned taker orders: 122
- unfiltered cheap YES: 56
- frozen primary branch: **39 signals / 22 conditions**
- of the 39 signals, **21** tokens are in the admitted 882-token d40 universe
  and **18** are outside it (10 conditions).
- The 18 outside tokens are rejected as
  `token_not_in_admitted_universe`; no tape was invented or silently backfilled.

## Primary 30-second execution

| metric | value |
|---|---:|
| requests | 39 |
| causal full-depth books | 18 |
| request coverage | 46.15% |
| fills | 6 |
| filled shares | 41.788519 |
| buy notional | $2.290800026 |
| public fee | $0.021480 |
| max slippage | 1c/share |

The frozen request-coverage gate is 50%, so the verdict is
**DATA_INCOMPLETE_REQUEST_COVERAGE**, not a strategy win or a profitability
claim. The 100-fill gate is not reached either.

## What this means

The d40 tape is integrity-clean, but its collection universe was
`highest-temperature >= 500` and did not include 10 target-active conditions:
one `lowest-temperature` condition plus nine additional highest-temperature
conditions. The missing signals cannot be repaired from d40 because those
tokens were never collected. The next run must use a pre-registered expanded
universe that includes the target-active conditions, then repeat the same
execution gate without changing the signal rule.

## Boundary

No settlement or PnL was used. Authenticated own-order lifecycle, exact own
queue position, partial maker fills, cancel/replace and private fee receipts
remain `DATA_BLOCKED`; PnL remains `PNL_PENDING`; production remains `NO-GO`.
