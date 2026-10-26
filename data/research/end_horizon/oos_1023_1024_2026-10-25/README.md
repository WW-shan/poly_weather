This directory now contains only a quarantine marker used by `watchdog.py`.
The six non-causal replay payloads, their logs, and the original `done.json`
(all produced with future `settle_cutoff=2026-10-27T12:00:00Z`) were moved to
`data/research/_quarantine_2026-10-26/oos_noncausal_2026-10-26/`. They are
historical diagnostics, not gate evidence. The active `done.json` is a
metrics-free marker so the supervisor does not rerun the completed one-shot
job and no stale OOS numbers remain in this active result directory.

A previously started `oos_watch` process finished after the first cleanup and
rewrote the same non-causal payloads. That second copy is isolated under
`.../oos_noncausal_2026-10-26/rerun_after_cleanup_2026-10-26/`; the process has
exited. The active `done.json` remains a metrics-free marker, so the supervisor
will not start it again.
