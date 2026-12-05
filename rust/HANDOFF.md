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
  `data/research/rust_collector/2026-12-05_pilot_24h_adr040_final_coverage.json`
  (binary `git_sha=95f1d9d`; SHA-256
  `90adb8a61819a6780be30bc03928e6f844c3d95e3627fac8b247398c4d6264e4`).
  The raw local copy is
  `data/rust/pilot-snapshots/final-coverage-24h-postrun-adr040-final.json`
  (179,847,816-byte peak RSS).
- Superseded evidence: `final-coverage-24h-postrun.json` (pre-ADR-040) and
  `2026-12-05_pilot_24h_adr040_debounce_coverage.json`. Keep them as history;
  do not cite their ready/fidelity numbers as the final result.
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
`replay_fidelity_pass=true`; 13,436 gaps; 54,562 public trades;
160/174 complete trade sweeps; 887/887 observed lifecycle closes; 172
exact-settled legs; 5,604 books ready at the end.

The remaining readiness reasons are exactly four: the 0.8447 minimum per-leg
ready fraction (a short-window Wellington market), both public trade and
lifecycle denominators being self-derived, and 24h < 7d. The unresolved-gap
gate (61 s <= 300 s) and replay-fidelity gate now pass.

The worst leg has 9,298,517 ms active and 7,854,263 ms ready (0.8447). It was
admitted late with a 2.58-hour active window, received its first book after
10.6 s, had no collector-emitted gap, and ended usable. This is short-window
denominator / repair-churn evidence, not a missing-book hole. ADR-040 records
two possible policy changes, neither implemented, so the strict definition
remains.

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
- A 250 ms pending mismatch window suppresses transient split-frame touch
  mismatch false positives; a mismatch persisting for 250 ms still raises
  `repair_required`.
- A full-depth repair snapshot from the owning shard may close an unready book
  when its timestamp trails by at most 500 ms. Older and cross-shard snapshots
  remain rejected.
- A coverage `Gap` invalidates the book cache so a subsequent REST snapshot can
  actually repair the book.
- `never_ready_legs` is the true never-ready count; `unready_at_end_legs` is the
  replay-fidelity denominator.
- The coverage JSON emits `lifecycle_coverage_basis`,
  `unready_at_end_legs`, and the worst leg.
- A planned `duration_complete` stop drains one full REST resync cycle plus
  30 s before writing the final heartbeat and `SessionEnd`; the real drain
  canary proves the path.

Verification: 259 Rust tests pass, and `cargo fmt --check` plus
`cargo clippy --all-targets -- -D warnings` are clean.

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
4. **Historical journal verification.** The 24h journal has no terminal
   `SessionEnd`, so its final scan cannot support a completeness claim. Future
   runs must close the writer explicitly; the old journal remains readable only
   with `--allow-unverified-journal`.
5. **Private data.** Exact own queue, private order lifecycle, cancel/replace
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
are `DATA_INCOMPLETE` for the 24h pilot, `DATA_BLOCKED` for private
lifecycle/queue/fees, `PNL_PENDING`, and `NO-GO`.
