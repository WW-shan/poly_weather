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

## 24h pilot (completed, DATA_BLOCKED)

- Session: `df16ff5b45364a08b6af073ca71beab4`
- Journal: `data/rust/pilot/weather/<session>/events.jsonl.gz`
- Duration: 86,475,003 ms; 232,452,444 records; 24,708,357,982 compressed bytes;
  159,972,999,522 logical bytes.
- The journal was killed outside a graceful stop, so it has no `SessionEnd`
  marker; `journal_verified=false`.
- Corrected coverage evidence (tracked):
  `data/research/rust_collector/2026-12-05_pilot_24h_adr040_coverage.json`.
  The raw local copy is
  `data/rust/pilot-snapshots/final-coverage-24h-postrun-adr040.json`
  (binary `git_sha=694f8fd`, ~19 min, 197 MB peak RSS).
- Superseded evidence: `final-coverage-24h-postrun.json` (pre-ADR-040). Keep it
  as history; do not cite its ready/fidelity numbers.
- Post-run resolution evidence:
  `data/rust/pilot-snapshots/postrun-resolution-24h.json` (2.1 MB, applied:
  781 closes, 49 settlements).

Verdict: **DATA_BLOCKED**, not `MM_BACKTEST_READY`.

Key numbers: `leg_active_ms=455,845,166,252`;
`leg_ready_ms=443,585,360,126` (97.31% pooled);
`leg_repair_required_ms=11,906,870,864`;
`minimum_leg_ready_fraction=0.0932`; `unresolved_gap_seconds=9,418`;
`never_ready_legs=0`; `unready_at_end_legs=68`;
`replay_fidelity_pass=false`; 14,687 gaps; 54,562 public trades;
160/174 complete trade sweeps; 887/887 observed lifecycle closes; 172
exact-settled legs.

The 68 unready legs are open at the end of the window and transiently
unusable. The journal cannot be repaired retroactively.

## Fixes in ADR-040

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
- `never_ready_legs` is the true never-ready count; `unready_at_end_legs` is the
  replay-fidelity denominator.
- The coverage JSON emits `lifecycle_coverage_basis` and
  `unready_at_end_legs`.
- A planned `duration_complete` stop drains one full REST resync cycle plus
  30 s before writing the final heartbeat and `SessionEnd`.

Verification: 253 Rust tests, `cargo fmt --check`, and
`cargo clippy --all-targets -- -D warnings` pass.

## Open blockers

1. **Independent denominators.** Public trade and lifecycle coverage are both
   derived from the journal itself. The seven-day launch gate requires an
   independently attested denominator file
   (`polyweather.attested_denominators.v1`) passed with `--denominators`.
   Without it, `launch-decision` is `BLOCKED_PILOT_GATE`.
2. **Full 7-day window.** Not started; blocked by (1). Use the release binary
   and the planned-stop drain once (1) is resolved.
3. **Cross-shard residual.** Same-generation reassignment still loses a
   measured 0.0099% of distinct delta contents (370 of 3,750,198 across 63
   tokens). Needs per-token content dedup on the public `hash` or a generation
   bump on reassignment.
4. **Private data.** Exact own queue, private order lifecycle, cancel/replace
   confirmations, private fee receipts, and PnL remain `DATA_BLOCKED`,
   `PNL_PENDING`, and `NO-GO`.

## Starting a future 7-day run (after the denominators are attested)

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
are `DATA_BLOCKED` / `PNL_PENDING` / `NO-GO`.
