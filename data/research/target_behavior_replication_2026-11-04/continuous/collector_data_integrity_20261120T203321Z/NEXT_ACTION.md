# Next action

1. Treat session `03ca0550de71484d9ab5933f5ae6622a` as the current verified
   public L2 evidence: 868/868 ready, 0 gaps, 0 reconnects,
   `session_complete=true`, replay `coverage_complete=true`.
2. Keep the natural-boundary gate for every future session. Do not use the
   live successor `3ab0ec8c6bfe4aebab45bd22d7b5c732` as evidence until it has a
   stop boundary and an independent replay.
3. Resolve the server-book provenance gate: 21,380/39,663 available and 1,660
   top mismatches. Do not lower the 95% gate.
4. Obtain authenticated own-order lifecycle evidence (queue position, partial
   fills, maker/taker role, cancel/replace, fee receipts) if exact personal
   execution replay is required. Public L2 supports public placement/fill
   simulation but cannot prove a private order's queue position.
5. Do not collect non-highest-temperature markets or below-$500 markets for
   this backtest lane. Preserve both YES and NO legs for every admitted market.
6. Production remains **NO-GO**. Overall data remains **DATA_INCOMPLETE** because
   provenance and private lifecycle evidence are still missing.
