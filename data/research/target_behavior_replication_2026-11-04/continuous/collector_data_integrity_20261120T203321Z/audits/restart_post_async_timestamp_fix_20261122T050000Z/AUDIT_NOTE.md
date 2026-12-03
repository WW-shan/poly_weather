# Restart and bounded soak after async/time-semantics fixes

- UTC window: 2026-11-21T21:00Z onward (local 2026-11-22 05:00 CST).
- Code change under test: `run_period()` now awaits
  `fetch_missing_books_bounded()` directly; no thread-owned event loop.
- Replay change under test: receive-order applies small server-time regressions
  without rewinding the server-time watermark, matching the live BookCache
  contract. The regression remains a session-completeness anomaly.
- Restart: old launchd PID 11839 and children 11842/11843/11844 all exited;
  new parent PID 29644 with expected children 29646/29647/29648. No duplicate
  launchd family was found.
- 60-sample, 5-second soak: family RSS 222,944–247,888 KiB; L2 RSS
  82,432–95,232 KiB; swap 814.5 MiB flat; PID set stable; buffer pending 0;
  buffer drops 0; status 2,989–4,022 bytes. The fifth PID (30265) was the
  expected short-lived resolution child, not a leak.
- Current-day L2 tape: 12,915,044 bytes, 0 bad JSON, 2,949 starts, 2,940
  stops, 10 start-only sessions, 1 stop-only session, and **0 market events**.
  This is explicitly incomplete evidence.
- Status at checkpoint: 3,202 registered tokens, 0 ready, 4 missing fee
  schedules (two conditions with `feesEnabled=null` and no schedule), no
  market event types.
- Network recheck: direct CLOB timed out after ~6 s; configured proxy returned
  HTTP 451 (`error code: 1026`).
- Verdict: `PASS_MEMORY_BOUNDED_ERROR_PATH_ONLY`; data remains
  `DATA_BLOCKED`; production remains **NO-GO**. Do not treat session
  boundaries or tests as market-data completeness.
