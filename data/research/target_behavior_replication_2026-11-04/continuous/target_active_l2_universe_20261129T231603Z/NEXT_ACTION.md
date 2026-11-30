# Next Action

1. Keep this turn alive and poll session `e54e703a1f194b1d964af69d37a2da64`
   until its natural stop at `2026-12-01T03:02:56Z`.
2. Do not end the turn or restart the collector while the session is clean.
3. At stop, autofinish must produce admission evidence with replay 21/21,
   fee/boundary 11/11, trade coverage 27/27, and duration >=86,400s.
4. If and only if admission passes, run the unchanged target-taker protocol
   once with primary delay 30s and record the frozen gates.
5. PnL remains `PNL_PENDING`; private lifecycle/queue/fees remain
   `DATA_BLOCKED`; production remains `NO-GO`.
