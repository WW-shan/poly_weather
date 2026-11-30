# Next Action

1. Commit and push `PREREG_20261130T085600Z.json`, its hash, source hash
   manifest, deployment wrapper and updated mission records using explicit
   paths only.
2. Launch exactly one confirmation session through
   `caffeinate -dimsu zsh DEPLOY_CONFIRMATION_SESSION.sh <deploy-dir>`.
3. Keep this turn alive until the single natural L2 stop boundary exists.
   Confirm 4,906/4,906 tokens, 32/32 physical lanes, complete fees, two
   replicas per shard, zero gaps/reconnects/errors/stale/server-time
   regressions, and session duration in `[86,400, 86,700]` seconds.
4. Run `finalize_target_active_session.py` once. Require admission PASS,
   replay 21/21, continuity PASS, boundary/fee 11/11 and trade coverage 27/27.
5. Only if admission passes, prepare and run the unchanged frozen target-taker
   protocol exactly once with primary delay 30 seconds.
6. Record request coverage, fills, fee coverage, causal depth reconciliation
   and shared-depth audit without relaxing any gate.
7. Keep PnL `PNL_PENDING`, private lifecycle/queue/fees `DATA_BLOCKED` and
   production `NO-GO`; commit and push explicit evidence paths.
