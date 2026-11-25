# Phase 2 — Selected Target-Taker Execution

- **Status:** `PHASE2_COMPLETE_EXECUTION_GATE_DATA_INCOMPLETE_SAMPLE`
- **Production:** **NO-GO**
- **Orders submitted / signed:** 0 / 0
- **Independent audit:** **PASS**

## Selected signal

Target-owned taker orders, BUY YES, target VWAP < 0.30, no prior target maker
order in the same condition within one hour. **47** signals across **16**
conditions/events were frozen before execution.

## Primary 30-second result

| metric | value |
|---|---:|
| selected signals | 47 |
| causal full-depth books | 34 |
| request coverage | 72.34% |
| fills | 11 |
| filled shares | 127.369153 |
| buy notional | $6.085539 |
| public Weather fee | $0.057750 |
| fill rate vs causal books | 32.35% |

The inherited execution gate requires at least 100 fills. The branch therefore
returns **DATA_INCOMPLETE_SAMPLE**, not a pass and not a profitability verdict.

Rejections at 30 seconds: 18 slippage, 5 insufficient visible depth, 5 no book,
6 tick mismatch and 2 tokens outside the admitted universe. The delay
sensitivity is descriptive only: 5s/15s have 14 fills, 30s has 11, 60s has 6.

## Execution boundary

The replay uses only target-token book states from the full admitted session;
the global 952-token admission remains the authority for session completeness.
Target-token replay has zero gaps, zero deltas without a book, zero invalid
events, zero crossed books, zero server-time regressions and zero post-stop
events. Public fee schedules cover every causal request.

Exact maker placement, cancel/replace, partial maker priority, own queue
position and private fee receipts remain **DATA_BLOCKED**. No settlement or
PnL was used to select the branch.
