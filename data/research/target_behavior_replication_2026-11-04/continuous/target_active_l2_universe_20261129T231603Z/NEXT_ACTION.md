# Next Action

1. Commit and push the fresh snapshot, preregistration, source hashes,
   preflight evidence and mission records using explicit paths.
2. Confirm no L2 recorder, support worker or launchd job is running; preserve
   the stale advisory lock evidence.
3. Deploy one fresh 86,400-second session under `caffeinate` via
   `DEPLOY_CONFIRMATION_SESSION.sh`.
4. Record the start boundary, manifest hash, 5,214-token / 34-lane readiness,
   complete fees, and zero gaps/reconnects/errors.
5. Keep this turn alive through the natural stop. Do not terminate, restart or
   select a successor.
6. At stop, run `finalize_target_active_session.py` once. Require admission
   PASS, replay 21/21, continuity PASS, boundary/fee 11/11 and trade coverage
   27/27.
7. Only on admission PASS, prepare and run the unchanged frozen target-taker
   protocol exactly once with primary delay 30 seconds.
8. Record all gates and commit/push explicit evidence paths. PnL remains
   `PNL_PENDING`, private lifecycle/queue/fees `DATA_BLOCKED`, production
   `NO-GO`.
