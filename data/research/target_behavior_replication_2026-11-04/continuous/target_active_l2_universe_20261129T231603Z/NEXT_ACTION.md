# Next Action

1. Poll session `1770b2dfcafa412388ae7381f89a6425` and detached monitor PID `59372`; require
   running, 3,476/3,476 ready, complete fees, zero gaps/reconnects/errors and
   zero stale changes.
2. Keep the recorder/supervisor alive through the natural stop
   `2026-12-03T15:57:58.651204Z`; never start a successor.
3. At stop require duration in `[86,400, 86,700]` seconds and
   `session_complete=true`, `session_clean=true`.
4. Run `finalize_target_active_session.py` exactly once and require admission
   PASS, replay 21/21, continuity PASS, boundary/fee 11/11 and trade coverage
   27/27.
5. Only then run the unchanged target-taker protocol exactly once. Required:
   request coverage >=50%, fills >=100, fee coverage 100%, causal depth
   reconciliation 100% and limit/shared-depth audit 100%.
6. Keep PnL `PNL_PENDING`, private lifecycle/queue/fees `DATA_BLOCKED`, and
   production `NO-GO`.
