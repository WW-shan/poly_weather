# Next Action

1. Autofinish PID `61515` is armed and waiting for the single natural stop of
   session `1770b2dfcafa412388ae7381f89a6425` at
   `2026-12-03T15:57:58.651204Z`.
2. The session and detached monitor must remain clean: 3,476/3,476 ready,
   complete fees, zero gaps/reconnects/errors, and zero stale changes.
3. At natural stop the autofinisher waits for `DEPLOY_RESULT.json`, validates
   the 86,400-86,700 second boundary, and runs `finalize_target_active_session.py`
   exactly once.
4. Only on admission PASS does it prepare and run the unchanged target-taker
   protocol exactly once. Required: request coverage >=50%, fills >=100, fee
   coverage 100%, causal depth reconciliation 100% and limit/shared-depth audit
   100%.
5. Read `AUTOFINISH_RESULT.json` and final evidence. Never rerun the protocol.
   Keep PnL `PNL_PENDING`, private lifecycle/queue/fees `DATA_BLOCKED`, and
   production `NO-GO`.
