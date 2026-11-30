# Handoff — confirmation session running

- Mission: `target_active_l2_universe_20261129T231603Z`
- Goal: `01a22988-e4b3-7502-8fde-a5c96fb68299`
- Status: `RUNNING_CONFIRMATION_SESSION`
- Session: `f41743491abd4409bdc8776310764aa0`
- Start: `2026-11-30T09:13:12Z`
- Expected natural stop: `2026-12-01T09:13:12Z`
- Prereg: `PREREG_20261130T085600Z.json`
- Prereg SHA-256:
  `0db35f0c311ffa2eb62b864ed36d0e22bf438c11f0c090437bf942befeeb905a`
- Manifest: `a3b73732a7eff03650af50bc6a5b54c486d101782eb21996ff7541ed73755712`
- Start evidence: `artifacts/deploy_20261130T091300Z/STARTUP_CHECKPOINT.json`
- Events: `data/tape/l2/events_20261130_f41743491abd4409bdc8776310764aa0.jsonl`

Startup gates: 4,906/4,906 tokens ready and seen; 32/32 physical
connections; two replicas per logical shard; fresh snapshot; complete fees;
zero gaps, reconnects, lane reconnects or errors.

The deployment supervisor holds public `recorder.py` and `sweeper.py` support
workers and one L2 recorder under `caffeinate`. The L2 recorder is launched with
`--period-seconds 86400` and `--max-periods 1`, so it cannot start a successor.

**Do not end this turn before the natural stop.** At stop, run
`POST_SESSION_RUNBOOK.md` exactly once. Keep PnL `PNL_PENDING`, private
lifecycle/queue/fees `DATA_BLOCKED`, and production `NO-GO`.
