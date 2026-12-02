# Next Action

1. Keep this turn and session `6080dcfa256046e8b9566e1ff3618fd4` alive through `2026-12-03T08:21:41.361494Z`.
2. Poll `data/lake/l2_status.json` and the tape for a single natural stop.
3. At stop run `finalize_target_active_session.py` once; require admission PASS, replay 21/21, continuity PASS, boundary/fee 11/11, trade coverage 27/27.
4. Only then run the unchanged target-taker protocol exactly once.
5. PnL `PNL_PENDING`; private lifecycle/queue/fees `DATA_BLOCKED`; production `NO-GO`.
