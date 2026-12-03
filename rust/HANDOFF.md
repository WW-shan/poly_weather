# Handoff

Current state: deterministic core, public REST/WSS transport, condition-scoped
public trade sweeps, exact Gamma settlement polling, compressed streaming WAL,
replay/coverage, BBO integrity accounting, periodic full-depth REST resync, and
multi-leg execution simulation are implemented and canary-verified. The old
Python collector has not been restarted. The first 24-hour attempt was killed
by its launching shell after about 16 minutes and is historical evidence only.

Next checkpoints:
1. Keep `cargo fmt`, `clippy -D warnings`, and `cargo test` green.
2. The real 24-hour full-universe pilot is running under `data/rust/pilot`
   in tmux session `polyweather-pilot-24h` with the release binary, final
   gzip level-9 writer, and 240-second full-depth REST resync. Session
   `df16ff5b45364a08b6af073ca71beab4`, started `2026-12-03T15:47:17+08:00`;
   expected end `2026-12-04T15:47:17+08:00`.
3. After the pilot, run `coverage` and `replay` with the streaming commands;
   measure growth, trade-sweep completion, lifecycle closes, settled legs, and
   retention headroom.
4. Only then consider `DATA_COMPLETE`; a 7-day window, 20+ event clusters,
   500+ public trades, and 100+ settled legs are still required for
   `MM_BACKTEST_READY`.
5. Never claim MM backtest readiness from old d40/b272 manifests alone. Those
   are historical admission evidence, not a complete current MM data set.

## 2026-12-03 checkpoint

The post-fix five-minute full-universe canary recorded 1,081,794 records,
5,772 metadata-complete legs, zero catalog-absence lifecycle events, 1,422
touch-mismatch repair signals (0.133%), 58 successful periodic REST repairs,
and an arbitrary-leg replay in 4.38 seconds / 136 MB peak RSS. It projected
about 30 GB/day; the 7-day policy window is about 210 GB and fits the
current host budget. See `data/research/rust_collector/2026-12-03_post_fix_canary.json`.
The next required step is completing the 24-hour pilot, not another
architecture rewrite.

Public-only boundaries remain: private lifecycle/queue/fee evidence is
`DATA_BLOCKED`, PnL is `PNL_PENDING`, production is `NO-GO`.
