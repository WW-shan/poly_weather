# Handoff

Status date: 2026-12-06.

## Current state

The generic public Rust collector is implemented and tested: profile-driven
Gamma catalog, append-only membership, full-depth public CLOB books, REST
`/books` repair, condition-scoped public trade sweeps, exact Gamma settlement
polling, durable compressed WAL with a hash chain and `SessionEnd`, streaming
ordered replay, single-leg and multi-leg execution simulation, and a
coverage/readiness evaluator.

**A real seven-day collection is running now** (not a dry run):

- Session: `6932bf6122014a95992324a1f452120d`
- Collector PID: `3145`; `caffeinate` PID: `3146`
- tmux: `polyweather-full-7d`; monitor: `polyweather-monitor-7d`
- Started: epoch `1796482542` (2026-12-05 22:55 CST)
- Expected end: epoch `1797087342` (2026-12-12 22:55 CST)
- Journal: `data/rust/full/weather/6932bf6122014a95992324a1f452120d/events.jsonl.gz`
- Status: `data/rust/full/weather/6932bf6122014a95992324a1f452120d/status.json`
- Launch summary: `data/rust/full/launch-summary.json`
- Monitor log: `data/rust/full-snapshots/monitor-run.log`

Do not kill this process while it is collecting. The latest transport check
at 2026-12-06 10:47 CST was clean: `append_errors=0`, `parse_errors=0`,
~96.5M events, ~10.17 GiB gzip, and 280 GiB free disk (well above the 40 GiB
reserve). `registered_tokens` (5,840) is the session-cumulative set of every
admitted leg; it does not shrink when a condition closes or a book becomes
unusable. The status counter showed 1,367 ready tokens at that write; treat it
as diagnostic only because the running binary predates ADR-055. The live scan
below is the readiness input.
`last_error` contains accumulated trade-sweep below-checkpoint warnings and
REST missing-book warnings; `append_errors` and `parse_errors` remain zero.

The daily monitor is alive (`monitor_full_7d.sh`, PID 3319) and its first
snapshot is due at the 24-hour boundary. `window_snapshot.sh` previously
invoked `coverage` without `--allow-unverified-journal`; a live APFS clone
cannot contain `SessionEnd`, so the monitor would have failed at its first
snapshot. The script now always labels these point-in-time scans
`IN_PROGRESS_NOT_COMPLETE` and passes the unverified flag. A 2,000-record
fixture reproduced the old failure and passes after the fix.
The latest live point-in-time scan at 2026-12-06 10:47 CST, 11h51m into the
session (`data/rust/full-snapshots/manual-2026-12-06T1048.json`), read a
10.17 GB APFS clone (442 s, 294 MB peak RSS): 5,840 admitted legs, 561
observed condition closes, `never_ready_legs=0`, `unready_at_end_legs=6`
(active Miami, Etna and Denver legs in `repair_required` at the instant),
leg-ready fraction `0.9972661095`, `unresolved_gap_seconds=118`, 11,880
disconnect gaps / 239 reconnects, and replay fidelity false solely because of
those six transient states. Replay pass is true. An independent in-progress
re-sweep found 22,378 expected public trades against 22,256 observed
(`trade_coverage=0.9945482170`, above the 0.95 threshold) and 561/561
independent lifecycle closes. The full 7-day window still requires its own
final sweep. Evidence:
`data/research/rust_collector/2026-12-06_full_7d_11h51_independent_denominator_check.json`
(SHA-256 `d04268dbb2150d7c4488b0b4fea24d6d3782e0c69b3c6b72cc62e33b33987f5e`);
attestation SHA-256
`0a85d0acc42ce505a366d6b6aab7c5cfc50753ecc008a94ec1fbc1f9b20d0e28`.
Storage growth is ~20.59 GB/day compressed (7-day projection
~144.15 GB). This snapshot is `IN_PROGRESS_NOT_COMPLETE` and is not a
readiness claim.

A same-day catalog reconciliation found the live active Gamma catalog has
2,359 conditions / 4,718 legs, exactly the 5,840 admitted legs minus two legs
for each of the 561 lifecycle closes; all current catalog legs are present in
append-only membership. Evidence:
`data/research/rust_collector/2026-12-06_full_7d_11h51_catalog_reconciliation.json`.
An independent Gamma resolution sweep covered 2,920/2,920 admitted conditions.
The event-time snapshot still reports `settled_legs=0` because it did not load
postrun evidence; the rebuilt ADR-058 sweep now finds 561/561 in-window closed
conditions with exact Gamma settlement (572/572 including 11 closes after the
snapshot window). The final event-time scan with postrun evidence will count
those legs; until then this remains `IN_PROGRESS_NOT_COMPLETE`.

The status counter bug behind the apparent 5,840/3,258 gap is also fixed for
future collector starts: `apply_repair_books` used to clear every requested
token before a periodic `/books` resync, so an omitted illiquid book removed a
valid websocket book from the in-memory `ready_tokens` set forever. It now
only requires a missing REST book when that token was already unready; an
already-ready token keeps its state. Two focused tests cover both sides.

## 24h pilot readiness

The historical 24h journal (`df16ff5b45364a08b6af073ca71beab4`, 232,452,444
records, 24,708,357,982 compressed bytes, 86,475,003 ms) was re-scanned by the
v4 release binary at `git_sha=47b2ec2`:

- `status=DATA_COMPLETE`, `pilot_pass=true`, `mm_pass=false`
- only readiness reason: `full duration 86475003ms is below 7d`
- admitted / metadata-complete legs: 7,378 / 7,378
- `leg_active_ms=455,845,166,252`; `leg_ready_ms=455,516,478,358`
- `minimum_leg_ready_fraction=0.9989574188`
- `max_short_leg_unready_ms=37,115`; `max_startup_latency_ms=37,545`
- `unresolved_gap_seconds=61`; `touch_mismatch_fraction=0.0010774224`
- `trade_coverage=0.9947169956` (independent denominator 52,243; 51,967 observed)
- lifecycle `887/887` closes; `settled_legs=172`; `active_event_clusters=378`
- `replay_pass=true`; `replay_fidelity_pass=true`

Tracked v4 evidence:

- `data/research/rust_collector/2026-12-05_pilot_24h_attested_v4_coverage.json`
  (SHA-256 `67e9f5a3dc6abbf819457634d6fac1de2eea77959d7b3c2b133b1c6ffb0e6200`)
- `data/research/rust_collector/2026-12-05_pilot_24h_v4_launch_decision.json`
  (SHA-256 `a4eb2601a38a458a26e982ff23f7cf0c428f9399e1b8b9501388a957e315d75f`)

The historical journal has no `SessionEnd` marker, so `journal_verified=false`.
`DATA_COMPLETE` is a pilot data-threshold verdict only; it is not a completeness
proof, an `MM_BACKTEST_READY` claim, or a PnL claim. The v4 launch decision is
`START_7D`, `pnl_status=PNL_PENDING`, `production=NO-GO`.

A stricter v5 audit of the same journal with the ADR-049 reorder buffer
(`git_sha=57c43f2`) reports `DATA_BLOCKED`: 21,457 cross-shard delta contents
never appear on the owning stream, and one active leg ends `repair_required`.
Evidence:
`data/research/rust_collector/2026-12-06_pilot_24h_strict_cross_shard_coverage.json`
(SHA-256 `4d49a21d2d5d2e36e457a20326053343742682e398f61135e7d06cfc6a575ee3`).
This is the old binary's dual-subscription residual. It does not retcon the
v4 launch decision, but the historical 24h journal is not perfectly
replay-complete, and the seven-day run must prove its own cross-shard count.

## Fixes after the v4 scan (ADR-049..053)

The code in the working tree (and the 24h rescan binary) adds:

- Cross-shard content dedup with a bounded per-token delta fingerprint and a
  five-second reorder buffer. Cross-shard copies are never applied directly:
  the owner copy removes them as duplicates; content that never appears on the
  owner stream is counted as unmatched and forces `repair_required`. A
  provably newer cross-shard full-depth snapshot may take ownership. A direct
  merge was measured on a 24h preview and rejected because the interleaved
  streams corrupted books (6.05M merged deltas, two unusable legs).
- A lower-generation delta from the owning shard is stale, not a false gap;
  a higher generation is adopted once so later frames do not repeat the gap.
- `scan_journal*` takes a typed `IndependentDenominators` (source, SHA-256,
  observation time, session, window). Bare integers can no longer become
  `IndependentSupplied` at the library boundary.
- Replay admits tokens only through membership; metadata-only conditions
  cannot create books or terminal events. Reopened `Active` conditions are
  re-added. Deferred terminal events are ordered strictly before the current
  record's `(received_at_ms, sequence)`, not by exchange decision time.
- Token-filtered replay keeps every `TradeSweep` boundary so ambiguous-trade
  fingerprints reset correctly.
- A final pending touch mismatch at scan end opens the repair interval at the
  debounce expiry and fails `replay_fidelity_pass`; it can no longer look
  usable.
- A failed catalog membership append is an explicit `Failed` commit and can no
  longer update `latest_markets`/tradable scope. Duplicate `/books` rows are
  recorded as repair errors instead of silently dropped.

Verification: `cargo fmt --check`, `cargo test --all-targets`, and
`cargo clippy --all-targets -- -D warnings` pass. The exact test count and v5
rescan evidence are recorded in `rust/STATUS.md` and
`data/research/rust_collector/` after this handoff was written.

## Remaining open items

1. **7-day evidence.** The full run must finish with a terminal `SessionEnd`,
   then a `denominator-sweep` must produce its own attested denominators, and
   a coverage scan + launch decision must be generated. Without those, the
   seven-day window remains unverified and `MM_BACKTEST_READY` is not claimed.
2. **v5 rescan.** The same 24h journal is being re-scanned with ADR-049..053 to
   confirm the cross-shard merge and new fidelity behavior. The v4 files remain
   historical evidence and must not be overwritten.
3. **Late-arriving closed-leg gaps.** Coverage intervals are receive-order
   based and closed at exchange time. A gap observed after a close but with an
   exchange timestamp inside the window is counted in
   `diagnostics.late_gaps_after_close`; it cannot be back-applied to the
   interval set. This is a documented residual, not a silent pass.
4. **Private boundary.** Exact own queue, private order lifecycle,
   cancel/replace confirmations, private fee receipts, and PnL remain
   `DATA_BLOCKED`, `PNL_PENDING`, and `NO-GO`.

## Post-run commands

```bash
cargo build --release --manifest-path rust/collector/Cargo.toml

./rust/collector/target/release/polyweather-collector resolution-sweep \
  --events data/rust/full/weather/6932bf6122014a95992324a1f452120d/events.jsonl.gz \
  --out data/rust/full/weather/6932bf6122014a95992324a1f452120d/postrun-resolutions.json \
  --proxy socks5://127.0.0.1:10808

./rust/collector/target/release/polyweather-collector coverage \
  --events data/rust/full/weather/6932bf6122014a95992324a1f452120d/events.jsonl.gz \
  --profile rust/profiles/weather.toml \
  --resolutions data/rust/full/weather/6932bf6122014a95992324a1f452120d/postrun-resolutions.json \
  > data/rust/full/weather/6932bf6122014a95992324a1f452120d/coverage-pre-denominator.json
```

The pre-denominator coverage report supplies the exact session window needed by
`denominator-sweep`:

```bash
SESSION=6932bf6122014a95992324a1f452120d
./rust/collector/target/release/polyweather-collector denominator-sweep \
  --events data/rust/full/weather/$SESSION/events.jsonl.gz \
  --coverage data/rust/full/weather/$SESSION/coverage-pre-denominator.json \
  --postrun data/rust/full/weather/$SESSION/postrun-resolutions.json \
  --out-export data/rust/full/weather/$SESSION/denominator-trade-export.json \
  --out-attested data/research/rust_collector/full_7d_attested_denominators.json \
  --proxy socks5://127.0.0.1:10808

./rust/collector/target/release/polyweather-collector coverage \
  --events data/rust/full/weather/$SESSION/events.jsonl.gz \
  --profile rust/profiles/weather.toml \
  --denominators data/research/rust_collector/full_7d_attested_denominators.json \
  --resolutions data/rust/full/weather/$SESSION/postrun-resolutions.json \
  > data/rust/full/weather/$SESSION/coverage-final.json

./rust/collector/target/release/polyweather-collector launch-decision \
  --coverage data/rust/full/weather/$SESSION/coverage-final.json \
  --out data/research/rust_collector/full_7d_launch_decision.json
```

Keep the raw journal and denominator export under `data/rust/`; they are not
committed. A `DATA_COMPLETE` or `MM_BACKTEST_READY` badge is emitted only by
the evaluator against the completed journal; do not label it from file sizes or
elapsed time.

Nothing in this handoff authorizes private API access, signing, order
submission, or a production deployment.
