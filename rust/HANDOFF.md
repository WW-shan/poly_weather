# Handoff

Current state: deterministic core, public REST/WSS transport, condition-scoped
public trade sweeps, exact Gamma settlement polling, compressed streaming WAL,
replay/coverage, and execution simulation are implemented and canary-verified.
The old Python collector has not been restarted.

Next checkpoints:
1. Keep `cargo fmt`, `clippy -D warnings`, and `cargo test` green.
2. The real 24-hour full-universe pilot is running under `data/rust/pilot`
   with the release binary and final gzip level-9 writer. Session
   `b0c5af35d49b4be7a6511594058611a9`, started `2026-12-03T13:50:11+08:00`;
   expected end `2026-12-04T13:50:11+08:00`.
3. After the pilot, run `coverage` and `replay` with the streaming commands;
   measure growth, trade-sweep completion, lifecycle closes, settled legs, and
   retention headroom.
4. Only then consider `DATA_COMPLETE`; a 14-day window, 20+ event clusters,
   500+ public trades, and 100+ settled legs are still required for
   `MM_BACKTEST_READY`.
5. Never claim MM backtest readiness from old d40/b272 manifests alone. Those
   are historical admission evidence, not a complete current MM data set.

## 2026-12-03 checkpoint

The deterministic core, public transport, live full-universe canaries, replay,
coverage, and execution simulator are implemented and verified. The next
required step is a real 24-hour full-universe pilot, not another architecture
rewrite. See `rust/STATUS.md` and
`data/research/rust_collector/2026-12-03_full_universe_canary.json`.

Public-only boundaries remain: private lifecycle/queue/fee evidence is
`DATA_BLOCKED`, PnL is `PNL_PENDING`, production is `NO-GO`.
