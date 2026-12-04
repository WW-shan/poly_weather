# Handoff

Current state: generic public Rust collector, deterministic replay/book core,
condition-scoped public trade sweeps, exact Gamma settlement polling, compressed
streaming WAL, coverage/readiness evaluator, streaming single-leg and multi-leg
execution replay, and append-only membership are implemented and verified. The
old Python collector has not been restarted.

The first 24-hour attempt (`b0c5af35...`) was killed by its launching shell
after about 16 minutes and is historical evidence only.

## Live 24-hour pilot

- tmux: `polyweather-pilot-24h`
- PID: `7008`
- session: `df16ff5b45364a08b6af073ca71beab4`
- started: `2026-12-03T15:47:17+08:00`
- expected end: `2026-12-04T15:47:17+08:00`
- journal: `data/rust/pilot/weather/df16ff5b45364a08b6af073ca71beab4/events.jsonl.gz`

At `2026-12-03T18:20:29+08:00`: 30,139,081 events, 5,926 registered/ready
tokens (new listings were appended after the initial 5,618), 3.1 GB compressed,
PID RSS about 177 MB, `last_error: null`. A stable-clone scan at 17:20 observed
19.1M records, 36 lifecycle closes, 72 legs by the historical closed-condition proxy, 11/11 complete trade
sweeps, 7,810 Data API trades, 0.161% touch-mismatch ratio, a 239-second
longest gap, 159 MB peak scan RSS in 97 s, and a 7-day projection of 223.6 GB.

The pilot process was launched before ADR-014. It may die during finalization
because the old binary re-reads the whole journal into memory. Its last synced
heartbeat and all prior records remain valid; evaluate the completed window
with the fixed streaming release binary. Do not restart or stop the process
before its deadline.

## Late 2026-12-03 implementation checkpoint

- Session finalization is O(1): record count comes from the writer sequence and
  logical bytes from an incremental counter; it no longer re-reads or
  decompresses the multi-day journal.
- `simulate` and `simulate-portfolio` stream journals with bounded memory. A
  real point-in-time clone of the live pilot produced two-leg fills with
  partial-fill aggregation and `own_fill_exact=false`; see
  `data/research/rust_collector/2026-12-03_portfolio_replay_checkpoint.json`.
- The new `truncated` trade-sweep flag is omitted while false so old journal
  record hashes remain valid; a page-cap-truncated pass can never count as a
  complete audit sweep.
- Readiness duration gates use exact milliseconds, avoiding a 7-day boundary
  off-by-one.
- `collect --min-free-gib N` stops cleanly with `stop_reason=disk_reserve`
  before the output volume is exhausted.
- Verification: `cargo fmt --check`, clippy `-D warnings`, all 80 Rust tests,
  and the Python `BookCache` oracle pass.

## Late cross-shard and repair-signal fixes

The 6h checkpoint (21:47) initially showed 98.75% ready and a 479-second gap.
Event-level inspection found the public market channel delivering the same
token on two shards: 564 of 5,438 sampled tokens had multi-shard deltas. The
collector now filters parsed events to each shard's assigned token set, and
replay ignores non-owning-shard deltas/snapshots. A second issue was
single-shard out-of-order exchange timestamps: they now set
`repair_required` rather than erasing data readiness, while execution still
refuses them. `/books` repair retries three times with short delays.

A point-in-time 6h44m rescan (69.97M records, 7.51GB, SHA-256
`7b233c89...da53c`) now reports 99.879% ready leg-time, a 14-second maximum
gap, zero boundary-unready tokens, a 3.79% repair-required leg-time
fraction, 46/46 complete trade sweeps, 17,981 Data API trades, 56/56 lifecycle
closes, 72 exact-settled legs, and 0.1227% touch mismatches. It remains `IN_PROGRESS_NOT_COMPLETE`; the 24h and 7-day gates are
still open. Compact evidence:
`data/research/rust_collector/2026-12-03_pilot2_6h44_shard_repair_diag.json`.

## Resolution starvation fix

The 24-hour pilot used a non-rotating resolution worker that always took the
first 20 catalog-absent condition IDs. Closed conditions that Gamma kept
unresolved could starve later lifecycle/settlement candidates. The fixed
worker rotates with a lexicographic cursor and the weather profile polls every
10 seconds. The old pilot's final scan may therefore be lifecycle-incomplete;
the 7-day run must use the fixed binary. This is recorded in ADR-021 and is
not a reason to relax the 7-day lifecycle gate.

## Pre-24h pilot scan and launch exception

At 18.1 hours, a point-in-time scan (`pre24h.json`, 810.5 s, 151 MB peak RSS)
found 95.7% ready leg-time, a 29,385-second maximum gap, 564 boundary-unready
tokens, 96/96 observed lifecycle closes, and 72 exact-settled legs. The sampled
unready tokens were closed December 3 weather markets with public Gamma
`closedTime`, starved by the old non-rotating resolver. The rotating resolver
is fixed and tested; the transition watcher is configured with the explicit
`old_non_rotating_resolution_worker` exception. The pilot remains
`DATA_INCOMPLETE`; the 7-day gates are unchanged.

## Operational commands for the handoff

The 24-hour pilot is still PID `7008` and must not be restarted. The
`polyweather-transition-7d` tmux watcher is now waiting for it, for the final
coverage scan, and for either `pilot_pass=true` or the explicitly recorded
`old_non_rotating_resolution_worker` exception before launching the 7-day
collector. The watcher
`data/rust/pilot-snapshots/finalize-pilot-24h.sh` waits for it and rebuilds the
latest release before running coverage, arbitrary-leg replay, and portfolio
simulation. The live `ready_tokens` field includes ever-admitted, now-closed
tokens; it is not the coverage denominator.

Do not start the 7-day run before the 24-hour process has ended and the
finalizer has rebuilt the release. The checked-in scripts provide the
reproducible path:

```bash
# launch (new random session directory under data/rust/full/weather)
mkdir -p data/rust/full
tmux new-session -d -s polyweather-full-7d \
  "cd /Users/ww/Project/poly_weather && \
   caffeinate -i ./rust/collector/target/release/polyweather-collector collect \
     --profile rust/profiles/weather.toml --out data/rust/full \
     --duration 7d --min-free-gib 40 --proxy socks5://127.0.0.1:10808 \
     > data/rust/full/collector.log 2>&1 & \
   echo \$! > data/rust/full/collector.pid; wait"

# daily snapshots (after filling in the actual session, PID, and start epoch)
tmux new-session -d -s polyweather-monitor-7d \
  "rust/collector/scripts/monitor_full_7d.sh \
     data/rust/full/weather/<session>/events.jsonl.gz \
     <session> data/rust/full-snapshots <pid> <start-epoch>"

# after the 7-day process ends at/after the deadline
rust/collector/scripts/finalize_full_window.sh \
  data/rust/full/weather/<session>/events.jsonl.gz \
  <session> data/rust/full-snapshots \
  '<token-a>:buy:<maker-price>:<size>' \
  '<token-b>:sell:<maker-price>:<size>' \
  data/rust/full/weather/<session>/postrun-resolutions.json
```

The final script writes `FINAL_SCAN_AWAITING_REVIEW`; only the Rust evaluator's
`MM_BACKTEST_READY` and a reviewed evidence file may support that claim.
The optional sixth path triggers a public Gamma `resolution-sweep` when absent
and passes `--resolutions` into coverage. That evidence is marked
`postrun=true` and is never backdated into event-time replay.

`rust/collector/scripts/coverage_with_postrun.sh` provides the same post-run
sweep/coverage path as a standalone command for a stopped journal.

## Next checkpoints

1. Keep fmt/clippy/test green.
2. Let the confirmed live pilot reach `2026-12-04T15:47:17+08:00`; then run
   `coverage`, arbitrary-leg `replay`, and hash-bound `simulate-portfolio`
   against the completed journal with the latest release binary.
3. Measure final compressed growth, coverage, trade sweeps, lifecycle closes,
   settled legs, trade coverage, touch mismatch, longest gap, and retention
   headroom. Save a compact reviewed report under
   `data/research/rust_collector/`.
4. Decide retention explicitly. The 7-day window projects about 224 GB; current
   free space is about 315 GB, and the 24-hour raw journal plus existing data
   consume about 45 GB. If headroom is tight, preserve compact evidence and a
   hash-bound replay sample before deleting a raw journal; never prune silently.
5. Rebuild the release binary from the latest source, then start the real 7-day
   full-MM window with `--duration 7d --min-free-gib 40` (see `rust/DEPLOY.md`).
6. Only a completed 7-day window that satisfies every readiness gate may be
   called `MM_BACKTEST_READY`. The current status remains `DATA_INCOMPLETE`.
7. Never claim MM readiness from old d40/b272 manifests alone.

Public-only boundaries remain: private lifecycle/queue/fee evidence is
`DATA_BLOCKED`, PnL is `PNL_PENDING`, production is `NO-GO`.
