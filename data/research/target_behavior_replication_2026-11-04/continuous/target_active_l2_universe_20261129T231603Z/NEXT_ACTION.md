# Next Action

1. Deploy one fresh 86,400-second session under `caffeinate` using `PREREG_20261202T082022Z_FINAL.json`.
2. Keep this turn alive through the natural stop.
3. At stop run `finalize_target_active_session.py` once and require admission PASS.
4. Only then run the unchanged target-taker protocol exactly once.
5. PnL `PNL_PENDING`, private lifecycle/queue/fees `DATA_BLOCKED`, production `NO-GO`.
