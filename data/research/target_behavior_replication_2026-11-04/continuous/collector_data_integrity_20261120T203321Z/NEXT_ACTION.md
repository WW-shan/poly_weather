# Next action

1. Preserve `1d8a54943d494af5b109c95860aa3a9c` and its replay/trade-coverage
   gates as the frozen public-data admission boundary. Do not rerun the same
   admission looking for a better economics result.
2. Keep the repaired collector running. If another upstream transport reset
   pollutes a live session, allow the watchdog to retire that failed session
   and start a successor; audit the successor rather than reusing polluted
   counters.
3. The next valid research experiment requires authenticated read-only
   own-order lifecycle evidence: placements, partial fills, queue position,
   cancel/replace and private fee receipts. This remains **DATA_BLOCKED**.
4. Do not submit live orders. PnL remains **PNL_PENDING**; production remains
   **NO-GO**.
