# Stage Y — Public Activity Signal Latency

- **Date:** 2026-11-05
- **Status:** read-only live latency probe; completed.
- **Production:** **NO-GO**.
- **Reproducer:** `scripts/target_live_signal_latency.py`
- **Output:** `stage_y_live_signal_latency_2026-11-05T0332Z/`

## Invalid predecessor

The first run in `stage_y_live_signal_latency_2026-11-05T0258Z/` is invalid:
all 411 activity polls returned HTTP 400 because the v2 endpoint is cursor-only
and requires `sort_by=TIMESTAMP` plus `sort_direction=DESC`. Its zero-signal
summary is not evidence of zero latency.

The fixed run below used the corrected query.

## Result

- duration: 1,200.68 seconds;
- polls: 357;
- target BUY fills: **73**;
- unique transactions: **64**;
- transient book-fetch errors: **4**;
- missing books: **7**;
- orders submitted: **0**.

| metric | p50 | p90 | max |
|---|---:|---:|---:|
| activity detection age | **13.14s** | 19.30s | 26.17s |
| book timestamp minus fill | 8.79s | 16.33s | 17.15s |
| executable slippage vs target | 4.00c | 7.80c | 9.70c |

Copyable at 5 shares within 1c:
**15/73 = 20.5%**. By side, YES was 8/34 and NO was 7/39.

All copyable observations had a book timestamp at or after the target fill
timestamp. The `cheap YES + size>5` exploratory subset had only five signals;
four were copyable across three conditions and four transactions. This is too
small to support a strategy, but it motivated the chain-latency probe.

No order was signed or submitted.
