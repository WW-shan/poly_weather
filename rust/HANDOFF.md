# Handoff

Status date: 2026-12-06.

## Current state

The generic public Rust collector is implemented and tested: profile-driven
Gamma catalog, append-only membership, full-depth public CLOB books, REST
`/books` repair, condition-scoped public trade sweeps, exact Gamma settlement
polling, durable compressed WAL with a hash chain and `SessionEnd`, streaming
ordered replay, single-leg and multi-leg execution simulation, and a
coverage/readiness evaluator.

**A corrective seven-day collection is running now** (not a dry run):

- Session: `127b81dec8e94ca3b5a36cf7a0f49083`
- Collector PID: `25894`; `caffeinate` PID: `25895`
- tmux: `polyweather-full-7d-v2`; monitor: `polyweather-monitor-7d-v2`
- Started: epoch `1796530032` (2026-12-06 12:07:12 CST)
- Expected end: epoch `1797134832` (2026-12-13 12:07:12 CST)
- Journal: `data/rust/full-v2/weather/127b81dec8e94ca3b5a36cf7a0f49083/events.jsonl.gz`
- Status: `data/rust/full-v2/weather/127b81dec8e94ca3b5a36cf7a0f49083/status.json`
- Launch summary: `data/rust/full-v2/launch-summary.json`
- Monitor log: `data/rust/full-v2-snapshots/monitor-run.log`
- Source: code commit `7741327`; release rebuilt 2026-12-06 11:59 CST
  with ADR-049 through ADR-059; the unknown-sha launch is the sole ADR-061
  provenance exception
- Binary: SHA-256
  `fcd6d60c7ea683ea10f687b1b8fe9da5c5287946b3f02a85b9a9aee7ce73e982`;
  it reports `git_sha=unknown` because it was built from the uncommitted
  ADR-059 worktree before commit `7741327` landed at 12:00:48 CST
- Launch provenance:
  `data/research/rust_collector/2026-12-06_full_7d_v2_launch_provenance.json`
  (SHA-256 `c959022b0c48dd10c10f6b255f0f9b0588aa1abcbefef3eb41e7e4afab2fff04`)

Do not kill this process while it is collecting. At the 2026-12-06 12:09 CST
startup check: `append_errors=0`, `parse_errors=0`, 250,206 events, 4,652
ready / 4,652 registered tokens, ~20 MB gzip, and 279 GiB free disk (well above
the 40 GiB reserve). `registered_tokens` is the session-cumulative set of every
admitted leg; it does not shrink when a condition closes or a book becomes
unusable. `ready_tokens` now preserves an already-ready book when a periodic
`/books` response omits that token (ADR-055).

A hash-bound smoke checkpoint at 2026-12-06 12:39 CST scanned a 464,720,156
byte clone 32 minutes into the run. It is `DATA_INCOMPLETE` only for duration,
independent-denominator, lifecycle, and settled-leg reasons (not
`DATA_BLOCKED`): 4,652/4,652 admitted/metadata-complete legs, no unready
tokens, no never-ready legs, 100 disconnected gaps / 1 reconnect, a 2-second
maximum gap, and zero cross-shard unmatched deltas. An arbitrary-leg
receive-time replay of the same clone scanned 4,487,931 records and ended with
a ready full-depth book (13 asks / 1 bid, version 1623, no token gap). Evidence:
`data/research/rust_collector/2026-12-06_full_7d_v2_smoke_evidence.json`
(SHA-256 `389d4b692ce40dd0d811625f653b5b2a15ee971eee4ec0af3d3c4611d619e9fd`).
This is a point-in-time smoke test, not a completed-window claim.

The daily monitor is alive (`monitor_full_7d.sh`, PID 26000); its first
snapshot is due at the 24-hour boundary (2026-12-07 12:07 CST).
`window_snapshot.sh` labels live APFS-clone scans `IN_PROGRESS_NOT_COMPLETE`
and passes `--allow-unverified-journal`. A 2,000-record fixture covers the
live-clone flag path.

The prior supervised attempt is historical, not part of the v2 window:
session `6932bf6122014a95992324a1f452120d` (output `data/rust/full`, old
binary at `git_sha=47b2ec2`, PID 3145) ran for 11h51m. Six active books
(Miami, Etna, Denver) were stuck in `repair_required` because the old
all-or-nothing `/books` repair discarded every returned full-depth book when
one requested token was omitted. A manual public `/books` probe returned all
six books, so the defect was client handling, not unavailable public data;
ADR-059 fixes it. The old process was stopped with SIGTERM after SIGINT failed
to reach the tmux foreground child. Its journal has no terminal `SessionEnd`,
no manifest, and a stale `status.json`. Keep it as ignored historical raw
evidence; never count it as a completed seven-day window.

The historical 11h51m point-in-time scan at 2026-12-06 10:47 CST
(`data/rust/full-snapshots/manual-2026-12-06T1048.json`) read a 10.17 GB
APFS clone (442 s, 294 MB peak RSS): 5,840 admitted legs, 561 observed
condition closes, `never_ready_legs=0`, `unready_at_end_legs=6` (active
Miami, Etna and Denver legs in `repair_required` at the instant), leg-ready
fraction `0.9972661095`, `unresolved_gap_seconds=118`, 11,880 disconnect gaps
/ 239 reconnects, and replay fidelity false solely because of those six
transient states. Replay pass is true. An independent in-progress re-sweep
found 22,378 expected public trades against 22,256 observed
(`trade_coverage=0.9945482170`, above the 0.95 threshold) and 561/561
independent lifecycle closes. The full 7-day window still requires its own
final sweep. Evidence:
`data/research/rust_collector/2026-12-06_full_7d_11h51_independent_denominator_check.json`
(SHA-256 `d04268dbb2150d7c4488b0b4fea24d6d3782e0c69b3c6b72cc62e33b33987f5e`);
attestation SHA-256
`0a85d0acc42ce505a366d6b6aab7c5cfc50753ecc008a94ec1fbc1f9b20d0e28`.
Storage growth is ~20.59 GB/day compressed (7-day projection ~144.15 GB).
This snapshot is historical pipeline evidence, not a readiness claim for v2.

A same-day catalog reconciliation found the live active Gamma catalog had
2,359 conditions / 4,718 legs, exactly the 5,840 admitted legs minus two legs
for each of the 561 lifecycle closes; all current catalog legs were present in
append-only membership. Evidence:
`data/research/rust_collector/2026-12-06_full_7d_11h51_catalog_reconciliation.json`.
An independent Gamma resolution sweep covered 2,920/2,920 admitted conditions.
The event-time snapshot still reported `settled_legs=0` because it did not load
postrun evidence; the rebuilt ADR-058 sweep found 561/561 in-window closed
conditions with exact Gamma settlement (572/572 including 11 closes after the
snapshot window). These counts remain historical pipeline evidence.

The old status counter's apparent 5,840/3,258 gap was caused by
`apply_repair_books` clearing every requested token before a periodic `/books`
resync, so an omitted illiquid book removed a valid websocket book from the
in-memory `ready_tokens` set forever. ADR-055 fixes it, and ADR-059 fixes the
all-or-nothing repair path. Treat the old status counter as diagnostic only and
use live coverage scans as the readiness input.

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

## Fixes after the v4 scan (ADR-049..059)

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
- ADR-054: live APFS-clone snapshots pass `--allow-unverified-journal` and
  remain `IN_PROGRESS_NOT_COMPLETE`; they cannot be mistaken for a completed
  journal.
- ADR-055: a periodic `/books` resync no longer clears an already-ready book
  merely because the public response omitted that illiquid token.
- ADR-056: the self-audit trade denominator excludes the collector's pre-window
  overlap; the ratio remains self-derived and is not a readiness denominator.
- ADR-057: `finalize_full_window.sh` defaults to a verified completed journal;
  `PM_ALLOW_UNVERIFIED=1` is the explicit interrupted-run escape hatch.
- ADR-058: Gamma's current `resolutionStatus` field is accepted alongside the
  legacy `umaResolutionStatus`; exact settlement still requires `closedTime`
  and exactly one 1 / remaining 0 outcome vector.
- ADR-059: `fetch_books_partial` journals and applies every returned full-depth
  book; only already-unready tokens are errors when missing. A failed snapshot
  append still removes readiness.

Verification: `cargo fmt --check`, `cargo test --all-targets`, and
`cargo clippy --all-targets -- -D warnings` pass. The exact test count and
strict v5 rescan evidence are recorded in `rust/STATUS.md` and
`data/research/rust_collector/`.

## Remaining open items

1. **v2 seven-day evidence.** The v2 run must finish with a terminal
   `SessionEnd`, then a `denominator-sweep` must produce its own attested
   denominators, and a coverage scan + launch decision must be generated.
   Without those, the seven-day window remains unverified and
   `MM_BACKTEST_READY` is not claimed.
2. **Day-1 checkpoint.** At 2026-12-07 12:07 CST the monitor writes
   `data/rust/full-v2-snapshots/day-1.json`; review ready coverage, gap
   duration, repair state, trade-sweep completeness, resolution progress, and
   storage growth. It remains `IN_PROGRESS_NOT_COMPLETE`.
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

SESSION=127b81dec8e94ca3b5a36cf7a0f49083
RAW=data/rust/full-v2/weather/$SESSION

./rust/collector/target/release/polyweather-collector resolution-sweep \
  --events "$RAW/events.jsonl.gz" \
  --out "$RAW/postrun-resolutions.json" \
  --proxy socks5://127.0.0.1:10808

./rust/collector/target/release/polyweather-collector coverage \
  --events "$RAW/events.jsonl.gz" \
  --profile rust/profiles/weather.toml \
  --resolutions "$RAW/postrun-resolutions.json" \
  > "$RAW/coverage-pre-denominator.json"
```

The pre-denominator coverage report supplies the exact session window needed by
`denominator-sweep`:

```bash
./rust/collector/target/release/polyweather-collector denominator-sweep \
  --events "$RAW/events.jsonl.gz" \
  --coverage "$RAW/coverage-pre-denominator.json" \
  --postrun "$RAW/postrun-resolutions.json" \
  --out-export "$RAW/denominator-trade-export.json" \
  --out-attested data/research/rust_collector/full_7d_v2_attested_denominators.json \
  --proxy socks5://127.0.0.1:10808

./rust/collector/target/release/polyweather-collector coverage \
  --events "$RAW/events.jsonl.gz" \
  --profile rust/profiles/weather.toml \
  --denominators data/research/rust_collector/full_7d_v2_attested_denominators.json \
  --resolutions "$RAW/postrun-resolutions.json" \
  > data/research/rust_collector/2026-12-13_full_7d_v2_coverage.json

./rust/collector/target/release/polyweather-collector launch-decision \
  --coverage data/research/rust_collector/2026-12-13_full_7d_v2_coverage.json \
  --out data/research/rust_collector/2026-12-13_full_7d_v2_launch_decision.json
```

Replay and portfolio evidence are separate required artifacts. Choose two
non-marketable maker orders after the window closes (the simulator refuses
marketable taker orders), then run:

```bash
TOKEN=<outcome-token-id>
rust/collector/scripts/select_maker_orders.sh \
  "$RAW/events.jsonl.gz" <seven-day-end-epoch-ms> > "$RAW/maker-orders.txt"

./rust/collector/target/release/polyweather-collector replay \
  --events "$RAW/events.jsonl.gz" --token "$TOKEN" --clock receive \
  > data/research/rust_collector/2026-12-13_full_7d_v2_replay.json

./rust/collector/target/release/polyweather-collector simulate-portfolio \
  --events "$RAW/events.jsonl.gz" \
  --order "$(sed -n '1p' "$RAW/maker-orders.txt")" \
  --order "$(sed -n '2p' "$RAW/maker-orders.txt")" \
  --participation 1 --latency-ms 0 \
  > data/research/rust_collector/2026-12-13_full_7d_v2_portfolio.json
```

Alternatively, `finalize_full_window.sh` runs coverage, replay, and portfolio
with the capability preflight; it does not replace the independent
`denominator-sweep` or the final attested-denominator coverage above. Every
portfolio fill must remain `own_fill_exact=false` and PnL must remain
`PNL_PENDING`.

Keep the raw journal and denominator export under `data/rust/`; they are not
committed. A `DATA_COMPLETE` or `MM_BACKTEST_READY` badge is emitted only by
the evaluator against the completed journal; do not label it from file sizes or
elapsed time.

Nothing in this handoff authorizes private API access, signing, order
submission, or a production deployment.
