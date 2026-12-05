# Handoff

Status date: 2026-12-05.

## Current state

The generic public Rust collector is implemented: profile-driven Gamma catalog,
append-only membership, full-depth public CLOB books, REST `/books` repair,
condition-scoped public trade sweeps, exact Gamma settlement polling, durable
compressed WAL with a hash chain and `SessionEnd`, streaming ordered replay,
single-leg and multi-leg execution simulation, and a coverage/readiness
evaluator.

No collector process is running and no collector service is loaded. The
historical Python collector (`scripts/research_collector.py` and
`deploy/com.polyweather.research-collector.plist`) is retained as research /
differential reference only. `deploy/preflight.sh` is opt-in via
`POLYWEATHER_LEGACY_PYTHON_PREFLIGHT=1`.

## 24h pilot (completed, DATA_INCOMPLETE, not MM-ready)

- Session: `df16ff5b45364a08b6af073ca71beab4`
- Journal: `data/rust/pilot/weather/<session>/events.jsonl.gz`
- Duration: 86,475,003 ms; 232,452,444 records; 24,708,357,982 compressed bytes;
  159,972,999,522 logical bytes.
- The journal was killed outside a graceful stop, so it has no `SessionEnd`
  marker; `journal_verified=false`. The final scan is point-in-time evidence,
  not a completeness proof.
- Final tracked coverage evidence:
  `data/research/rust_collector/2026-12-05_pilot_24h_attested_coverage.json`
  (binary `git_sha=0d7cb08`; SHA-256
  `fe736d2d157d995dd8b58a0750c14c4912260c9337c562e6ee8de717eb057f72`).
- Tracked independent denominator evidence:
  `data/research/rust_collector/2026-12-05_pilot_24h_attested_denominators.json`
  (SHA-256 `ecb8bf729b183bc73cb540127b874545fc85fe12ff633f51447dbd6de1c13ecf`).
  The raw 21 MB trade export is
  `data/rust/pilot-snapshots/denominator-24h-trade-export.json`
  (SHA-256 `bc69cc4fc2427f74f91fc341d319d6e8f91cbb43226604600f4a620e96c185c4`).
- Superseded coverage evidence: the pre-ADR-040 scan, the debounce scan, and
  `2026-12-05_pilot_24h_adr040_final_coverage.json`. Keep them as history; do
  not cite their self-derived denominator counts as the final result.
- Tracked launch decision:
  `data/research/rust_collector/2026-12-05_pilot_24h_launch_decision.json`
  (SHA-256 `6af22882758c94cb623a58b9863ba7b09eb2ce56dc0b9434b0326eb0856fccd7`);
  it is `BLOCKED_PILOT_GATE` without an explicit operator exception.
- Post-run resolution evidence:
  `data/rust/pilot-snapshots/postrun-resolution-24h.json` (2.1 MB, applied:
  781 closes, 49 settlements).

Verdict: **DATA_INCOMPLETE**, not `MM_BACKTEST_READY`.

Key final numbers: `leg_active_ms=455,845,166,252`;
`leg_ready_ms=453,345,136,488` (99.45% pooled);
`leg_repair_required_ms=2,171,737,984`;
`minimum_leg_ready_fraction=0.8446791031`;
`unresolved_gap_seconds=61`; `max_gap.reason=disconnected`;
`never_ready_legs=0`; `unready_at_end_legs=0`;
`replay_fidelity_pass=true`; 13,436 gaps; 160/174 complete trade sweeps; 172
exact-settled legs; 5,604 books ready at the end.

Independent denominators are now in place for the 24h evidence:

- public trade re-sweep expected 52,243 in-window trades; the journal observed
  51,967, coverage `0.9947169956` against the independent denominator;
- 2,595 Data API rows from the collector's initial 120-second overlap predate
  the session window and are excluded from the numerator;
- 276 expected trades were not observed in the journal; this 0.53% shortfall is
  below the 0.95 gate but retained as evidence;
- Gamma post-run lifecycle evidence gives 887/887 closes, basis
  `independent_operator_supplied`.

The remaining readiness reasons are exactly two: the 0.8447 minimum per-leg
ready fraction (a short-window Wellington market), and 24h < 7d. The gap,
trade-coverage, lifecycle-coverage, and replay-fidelity gates pass.

The worst leg has 9,298,517 ms active and 7,854,263 ms ready (0.8447). It was
admitted late with a 2.58-hour active window, received its first book after
10.6 s, had no collector-emitted gap, and ended usable. This is short-window
denominator / repair-churn evidence, not a missing-book hole. ADR-040 records
two possible policy changes, neither implemented, so the strict definition
remains.

## Fixes in ADR-040 and ADR-041

- Ready intervals coalesce; the accounting clock is monotonic.
- Gap and repair windows are spans, clipped at the exchange-time close.
- Lifecycle/settlement coverage closes at the exchange timestamp; post-run
  evidence may tighten an earlier close.
- A post-close book event cannot bank a gap past the close.
- Tick-size changes re-derive ready/repair state; a non-owning shard cannot
  advance the book clock.
- A cross-shard delta never transfers book ownership; only a full snapshot
  can. ADR-035's delta-takeover rule is superseded.
- Ambiguous public trades use the writer's per-sweep occurrence ordinal and
  per-payload high-water mark on the read side.
- A 250 ms pending mismatch window suppresses transient split-frame touch
  mismatch false positives; a mismatch persisting for 250 ms still raises
  `repair_required`.
- A full-depth repair snapshot from the owning shard may close an unready book
  when its timestamp trails by at most 500 ms. Older and cross-shard snapshots
  remain rejected.
- A coverage `Gap` invalidates the book cache so a subsequent REST snapshot can
  actually repair the book.
- `denominator-sweep` re-queries every admitted condition, exports canonical
  trade identities, and hashes the export plus separate post-run evidence into
  `polyweather.attested_denominators.v1`.
- Coverage excludes Data API rows from the initial overlap that predate the
  journal's first observed session record.
- `never_ready_legs` is the true never-ready count; `unready_at_end_legs` is the
  replay-fidelity denominator.
- The coverage JSON emits `lifecycle_coverage_basis`,
  `public_trades_before_window`, `unready_at_end_legs`, and the worst leg.
- The launch exception prefix now matches the current evaluator's
  `minimum leg ready fraction ...` reason; explicit `--allow-exception` is
  still required.
- A planned `duration_complete` stop drains one full REST resync cycle plus
  30 s before writing the final heartbeat and `SessionEnd`; the real drain
  canary proves the path.

Verification: 265 Rust tests pass, and `cargo fmt --check` plus
`cargo clippy --all-targets -- -D warnings` are clean.

## Open blockers

1. **7-day denominator attestation.** The 24h evidence now has independent
   denominators, but a future 7-day run must generate its own
   `denominator-sweep` export and attested file. Without it, the launch gate
   remains blocked.
2. **Short-window ready fraction.** The strict per-leg 0.995 gate rejects the
   active Wellington leg at 0.8447. The two defensible policy changes are in
   ADR-040 and are intentionally not applied.
3. **Full 7-day window.** Not started. Without an operator exception the
   current launch decision is `BLOCKED_PILOT_GATE`; any exception and the
   supervised planned-stop run remain separate operator decisions.
4. **Trade shortfall.** The independent denominator is 52,243 versus 51,967
   observed in-window journal rows. The 0.53% difference is below the gate but
   must be re-measured on the full 7-day run.
5. **Cross-shard residual.** Same-generation reassignment still loses a
   measured 0.0099% of distinct delta contents (370 of 3,750,198 across 63
   tokens). Needs per-token content dedup on the public `hash` or a generation
   bump on reassignment.
6. **Historical journal verification.** The 24h journal has no terminal
   `SessionEnd`, so its final scan cannot support a completeness claim. Future
   runs must close the writer explicitly; the old journal remains readable only
   with `--allow-unverified-journal`.
7. **Private data.** Exact own queue, private order lifecycle, cancel/replace
   confirmations, private fee receipts, and PnL remain `DATA_BLOCKED`,
   `PNL_PENDING`, and `NO-GO`.

## Starting a future 7-day run (after the pilot policy decision)

```bash
cargo build --release --manifest-path rust/collector/Cargo.toml

./rust/collector/target/release/polyweather-collector collect \
  --profile rust/profiles/weather.toml \
  --out data/rust/full \
  --duration 7d \
  --min-free-gib 40 \
  --proxy socks5://127.0.0.1:10808
```

Run it under a supervised service (launchd/systemd) so it survives the shell.
The collector writes `manifest.json`, `status.json`, and a terminal
`SessionEnd`. On `duration_complete` it waits one `book_resync_seconds` cycle
plus 30 s before closing the journal.

After the run:

```bash
./rust/collector/target/release/polyweather-collector coverage \
  --events data/rust/full/weather/<session>/events.jsonl.gz \
  --profile rust/profiles/weather.toml \
  --denominators data/research/rust_collector/attested-denominators.json \
  --resolutions data/rust/full/weather/<session>/postrun-resolutions.json

./rust/collector/target/release/polyweather-collector launch-decision \
  --coverage <coverage.json> --out <launch-decision.json>
```

`MM_BACKTEST_READY` requires every full-window gate to pass, including both
independent denominators, 7 days of duration, 100 exact-settled legs, and an
end-of-window usable book for every admitted leg. Until then the correct badges
are `DATA_INCOMPLETE` for the 24h pilot, `DATA_BLOCKED` for private
lifecycle/queue/fees, `PNL_PENDING`, and `NO-GO`.
