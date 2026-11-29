# B272 Target-Taker Execution — Phase 5

- **Status:** `DATA_INCOMPLETE_REQUEST_COVERAGE`
- **Production:** **NO-GO**
- **Orders submitted / signed:** 0 / 0
- **Independent audit:** **PASS** (17/17 checks)

## Input

- Session: `b2723bf0687547efbc31243b1a042751`
- Natural window: `2026-11-29T11:01:06.895935Z` through
  `2026-11-29T14:00:59.834740Z`
- b272 tape SHA-256:
  `f188f10e360b3482c4600c747efcd271a60a36c63785e639ed4d94f59a77803f`
- Exact-window target activity: 710 rows, 2 pages, cursor exhausted, zero errors.
- Public on-chain lifecycle: 491 target orders / 525 mapped fills; zero unmapped.

## Signal and coverage

- target-owned taker orders: 122
- frozen primary branch: **16 signals / 12 conditions**
- only **3/16** primary tokens are in the admitted b272 928-token universe;
  **13** are outside in **9** target-active conditions and are rejected as
  `token_not_in_admitted_universe`.

## Primary 30-second execution

| metric | value |
|---|---:|
| requests | 16 |
| causal full-depth books | 3 |
| request coverage | 18.75% |
| fills | 2 |
| filled shares | 28.408164 |
| buy notional | $3.000000036 |
| public fee | $0.024510 |
| max slippage | 1c/share |

The frozen coverage gate is 50%, so the result is
**DATA_INCOMPLETE_REQUEST_COVERAGE**, not a strategy verdict. The 100-fill gate
is not reached.

## Meaning

b272 is integrity-clean as a public L2 session, but its static collection
universe is not a target-active universe. The next valid step is a new,
pre-registered collection policy that includes target-active/newly listed
weather conditions, not a relaxed execution gate and not a repair of b272.

## Boundary

No settlement or PnL was used. Authenticated own-order lifecycle, exact own
queue position, partial maker fills, cancel/replace and private fee receipts
remain `DATA_BLOCKED`; PnL remains `PNL_PENDING`; production remains `NO-GO`.
