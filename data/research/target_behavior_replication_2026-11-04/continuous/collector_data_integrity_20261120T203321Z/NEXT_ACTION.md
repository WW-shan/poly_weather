# Next action

1. Keep `d40f8e08439548d68320276488001c27` running to its natural 10,800-second
   stop. Do not restart it while all 9 shards remain generation 1 with zero
   gaps/reconnects/errors.
2. Continue the 1-second status-mtime monitor and 10-second proxy-WS monitor.
   A failure must distinguish event-loop blocking (status file stops advancing)
   from blocked heartbeat/proxy transport (status advances while PING/PONG and
   download stop).
3. At natural stop, run the pre-registered replay and trade-coverage commands in
   `audits/public_l2_admission_d40_20261128T101600Z/`. Admit only on both PASS.
4. If `d40` fails, retain the tape and telemetry; do not relax gates or rewrite
   the session. Use the failure evidence to implement the smallest tested
   transport/heartbeat repair.
5. Private own-order lifecycle/queue/fees remain `DATA_BLOCKED`; PnL remains
   `PNL_PENDING`; production remains `NO-GO`. No credentials or orders.
