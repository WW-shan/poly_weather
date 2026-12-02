# Next Action

1. Deploy one fresh 86,400-second session using `PREREG_20261202T155246Z_FINAL.json` and the frozen snapshot.
2. Start a detached monitor with a five-minute checkpoint interval; never start a successor.
3. Keep the recorder/supervisor alive through the natural stop; require
   `session_complete=true`, `session_clean=true`, 3,476/3,476 ready, complete
   fees, zero gaps/reconnects/errors, zero stale changes and duration in
   `[86,400, 86,700]` seconds.
4. At stop run `finalize_target_active_session.py` exactly once and require
   admission PASS, replay 21/21, continuity PASS, boundary/fee 11/11 and trade
   coverage 27/27.
5. Only then run the unchanged target-taker protocol exactly once. Required:
   request coverage >=50%, fills >=100, fee coverage 100%, causal depth
   reconciliation 100% and limit/shared-depth audit 100%.
6. Keep PnL `PNL_PENDING`, private lifecycle/queue/fees `DATA_BLOCKED`, and
   production `NO-GO`.
