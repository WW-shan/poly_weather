# Handoff — confirmation session running

- Mission: `target_active_l2_universe_20261129T231603Z`
- Goal: `01a22988-e4b3-7502-8fde-a5c96fb68299`
- Status: `RUNNING_CONFIRMATION_SESSION`
- Session: `848e85cc477c41b6864eb7e493b7e90a`
- Start: `2026-11-30T10:47:37.905742Z`
- Expected natural stop: `2026-12-01T10:47:37.905742Z`
- Prereg: `PREREG_20261130T104500Z.json`
- Prereg SHA-256:
  `99be9433608eb9994e3134644d2fafab0e3dcd780924374a22bdf61aae322e01`
- Manifest: `2e3ffbc19ed1e0c34c6cff2b821cac0bba0e6badcb099703db47ed55528f1586`
- Start evidence: `artifacts/deploy_20261130T104700Z/STARTUP_CHECKPOINT.json`
- Events: `data/tape/l2/events_20261130_848e85cc477c41b6864eb7e493b7e90a.jsonl`

Startup gates: 5,214/5,214 tokens ready and seen; 34/34 physical connections;
two replicas per logical shard; fresh snapshot; complete fees; zero gaps,
reconnects, lane reconnects or errors.

The deployment supervisor holds public `recorder.py` and `sweeper.py` support
workers and one L2 recorder under `caffeinate`. The L2 recorder is launched with
`--period-seconds 86400` and `--max-periods 1`, so it cannot start a successor.

**Do not end this turn before the natural stop.** At stop, run
`POST_SESSION_RUNBOOK.md` exactly once. Keep PnL `PNL_PENDING`, private
lifecycle/queue/fees `DATA_BLOCKED`, and production `NO-GO`.
