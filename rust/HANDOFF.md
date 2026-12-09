# Handoff

Status date: 2026-12-09.

## Current state

The generic public Rust collector is implemented and tested: profile-driven
Gamma catalog, durable catalog-poll facts, append-only membership, full-depth
public CLOB books, REST `/books` repair, condition-scoped public trade sweeps,
exact Gamma settlement polling, durable compressed WAL with a hash chain and
`SessionEnd`, streaming ordered replay, single-leg and multi-leg execution
simulation, and a coverage/readiness evaluator.

**There is no active collector, monitor, cron job, or weather LaunchAgent.**
The all-active weather route was stopped by ADR-090 after measured failures at
both capacity and continuity:

- v18: 5,846 legs, `activity_infeasible=true`, 33 rebalances, 85 reconnects,
  1,551 legs unready at the end, 215,831 hash mismatches, 26,013 sequence-gap
  events.
- `shard_size=50` canary: `activity_infeasible=true`, 2,279 legs unready at the
  end, 146,760 hash mismatches, and WebSocket resets.
- `min_volume_24h=1000` `LIQUID_SUBSET`: capacity passed at 532 peak legs, but
  109,693 hash mismatches, 683 sequence-gap events, 230 legs unready at the
  end, and one failed REST repair. It is not full weather and not MM-ready.

All three are `DATA_BLOCKED`. The public feed has no exchange sequence, and the
`public_hash_bbo_resync_v1` fallback did not verify every applied event even on
the reduced universe. Do not restart a full-window run by tuning shard size or
relaxing continuity gates. A future MM attempt needs a materially different
ordered source or an independently justified continuity mechanism.

Raw historical journals were retired under the hash-bound manifest at
`data/research/rust_collector/retired_raw/2026-12-09_retired_raw_manifest.json`;
compact manifest/status/coverage evidence remains in that directory. The three
failure reports are `2026-12-09_v18_capacity_failure.json`,
`2026-12-09_shard50_canary_failure.json`, and
`2026-12-09_liquid_subset_canary_failure.json`. The catalog volume scan is
under `2026-12-09_weather_catalog/`.

The latest verified source state is commit `e8d0eb8a` with the immutable
binary `data/rust/bin/e8d0eb8a-39ba857e/polyweather-collector` (SHA-256
`39ba857e705583749e3cc3866d57cb694b80ddb62994e1e89a8be0206fc7c80d`).
`cargo fmt`, clippy, and 472 tests pass. This is source verification, not a
completed window.

The historical v17 session `fd40d4262b7f4400bec577a7f28f11af` was stopped
cleanly with SIGTERM and its raw journal retired. It remains historical
`DATA_BLOCKED` evidence. Do not promote it from elapsed time, and do not start
another collector without a new data-source/continuity decision.

The active research direction is target/behavior and diagnostic
market-structure work. Keep `data/tape`, target research, execution, queue,
settlement, audit, replay, and reporting code. PnL remains `PNL_PENDING` and
production remains `NO-GO`.

## Why v17 exists

ADR-071 replaced the whole-interval activity average with a rolling five-minute
window of ten-second **peak** buckets, because v14's 81-minute run still had 71
watchdog reconnects and rebalanced every ten minutes without clearing the
short bursts that create a websocket backlog. v15 measured the new design for
11h49m: 271 rebalances in the first hours decayed to none after 10:42 CST, and
watchdog reconnects stopped after 00:30 CST. Its full scan is strong evidence
for the shard design:

- `leg_ready_fraction=0.9989549`; `minimum_leg_ready_fraction=0.9984677`
- `max_startup_latency_ms=27,282`
- `never_ready_legs=0`; `unready_at_end_legs=0`
- `unresolved_gap_seconds=39`; `touch_mismatch_fraction=0.0018621`
- `replay_pass=true`; `replay_fidelity_pass=true`
- delivery 99.8084% within 5 s; 0.000703% at least 60 s late
- 1,120 exact-settled legs; 24,961 public trades; 560/560 self-consistent
  lifecycle closes
- storage 20.08 GB/day compressed; projected 7-day size 140.59 GB
- arbitrary-leg receive-clock replay over all 89,856,057 records, `pit_safe=true`
- two-leg portfolio replay submitted two orders but only one leg filled
  (three partial maker fills, 19.84 of 100 shares); inventory, queue
  consumption, zero maker fees and `own_fill_exact=false` are demonstrated,
  but cancel/replace and settlement were not exercised by that command and it
  is not a completed two-sided hedge

v15 is still `DATA_INCOMPLETE`, not `MM_BACKTEST_READY`: it is 11h49m long,
it has no independent trade or lifecycle denominator, and one external Gamma
outage (04:59:21-05:23:53 CST, 48 failed polls, maximum complete-poll gap
1,472,447 ms) violates the 120-second catalog-observation gate. The raw
journal is retained as measured evidence, but it is not a completed window.

A new post-ADR-081 run must finish without a >120 s complete-catalog gap,
must record complete capacity evidence with `infeasible=false` and
`retirement_failed=false`, and must prove one recognized continuity basis:
exchange sequence, or verified `public_hash_bbo_resync_v1` (every applied
snapshot/delta hash reconstructed, BBO matched, zero mismatches, zero gaps,
at least one successful non-empty REST repair applied after a point-in-time
initial anchor, and every tick/minimum-size/neg-risk change followed by a
verified event). The fallback is available on the current public feed
(`sequence: null`) but does not claim exact exchange sequence or private own
queue. If those source facts are available, the session must then receive:

1. a point-in-time coverage scan;
2. a fresh independent trade-denominator sweep and lifecycle-denominator
   attestation;
3. post-run Gamma resolution evidence (`resolution-sweep`) marked
   `postrun=true`;
4. an arbitrary-leg receive-time replay with `replay --token`;
5. a multi-leg portfolio replay with partial fills, fees, inventory,
   cancel/replace and settlement;
6. a retention/storage decision;
7. the final `finalize_full_window.sh` gate.

## Operator commands

```bash
cd /Users/ww/Project/poly_weather
S=fd40d4262b7f4400bec577a7f28f11af
RAW=data/rust/full-v17/weather/$S
BIN=data/rust/bin/ed0864e9-2b3a885b/polyweather-collector

# Live status (2 s heartbeat file)
cat $RAW/status.json

# Immutable point-in-time coverage snapshot
POLYWEATHER_COLLECTOR_BIN=$BIN rust/collector/scripts/window_snapshot.sh \
  $RAW/events.jsonl.gz data/rust/full-v17-snapshots/manual.json manual $S

# 24-hour checkpoint is written by the monitor at
# data/rust/full-v17-snapshots/day-1.json around 2026-12-08 11:22 CST.

# Final scan after the collector exits
$BIN coverage --events $RAW/events.jsonl.gz \
  --profile rust/profiles/weather.toml > data/rust/full-v17/final-coverage.json
```

Never delete the raw journal while it is the active candidate. Raw journals
stay under ignored `data/rust/`; only compact reviewed evidence is committed.

## Historical v2 (superseded by ADR-066)

The v2 session ran from 2026-12-06 12:07:12 CST with binary SHA-256
`fcd6d60c7ea683ea10f687b1b8fe9da5c5287946b3f02a85b9a9aee7ce73e982` and
`git_sha=unknown` (the ADR-061 dirty-tree exception). It used code commit
`7741327` and output `data/rust/full-v2`. At stop the journal was 3.87 GB and
its status file still said `running`; there is no `SessionEnd` or manifest.
Launch provenance:
`data/research/rust_collector/2026-12-06_full_7d_v2_launch_provenance.json`
(SHA-256 `c959022b0c48dd10c10f6b255f0f9b0588aa1abcbefef3eb41e7e4afab2fff04`).
The 32-minute smoke checkpoint remains point-in-time evidence:
`data/research/rust_collector/2026-12-06_full_7d_v2_smoke_evidence.json`
(SHA-256 `389d4b692ce40dd0d811625f653b5b2a15ee971eee4ec0af3d3c4611d619e9fd`).
It reported 4,652/4,652 admitted/metadata-complete legs, no unready tokens,
100 disconnected gaps / one reconnect, a 2-second maximum gap, and an
arbitrary-leg replay that ended with a ready full-depth book. Those facts do
not prove catalog completeness and must not be presented as a completed MM
window.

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
transient states. Receive-clock replay pass is true. An independent in-progress re-sweep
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

1. **Fresh seven-day evidence and the continuity gate.** The active v17 run
   is diagnostic only. After the user's manual rebuild/restart from current
   source, let the new session reach a terminal `SessionEnd`. Before calling it
   a candidate, verify `sequence_continuity` proves either exchange sequence or
   the verified `public_hash_bbo_resync_v1` basis with zero mismatches and
   successful REST repair. The current public feed sends `sequence: null`, so
   use the verified hash/BBO fallback; it does not claim exact sequence or
   private queue. If and only if that gate passes, run `finalize_full_window.sh`
   or the equivalent explicit stages: post-run resolution sweep,
   pre-denominator coverage, independent `denominator-sweep`, attested
   denominator coverage, arbitrary-leg receive-time replay, and
   settlement-aware multi-leg portfolio replay. Until those exist,
   `MM_BACKTEST_READY` is not claimed.
2. **Day-1 checkpoint.** At the new run's 24-hour boundary, review its
   point-in-time snapshot: catalog complete-poll count and
   max gap, ready coverage, gap duration, repair state, trade-sweep
   completeness, resolution progress, storage growth/compression, disk
   reserve, the delivery-latency distribution with its watchdog trip count,
   the recorded `shard_capacity` (`membership_tokens`, `subscribed_tokens`,
   `peak_subscribed_tokens`, `capacity_tokens`,
   `effective_max_tokens_per_shard`, `infeasible`, `retirement_failed`), and
   the `shard_rebalance` records (reason, retired tokens/conditions,
   retired/created shards, and the heaviest
   per-connection frame rate afterwards). It remains
   `IN_PROGRESS_NOT_COMPLETE`.
3. **Late-arriving closed-leg gaps.** ADR-075 now retroactively trims ready
   intervals and records the gap span when an in-window `Gap` arrives after
   the exchange-time close. `diagnostics.late_gaps_after_close` remains a
   counter/evidence surface, not an unhandled accounting exception.
4. **Diagnostic `--at_ms` cost.** `replay --at-ms` currently materializes the
   journal for a diagnostic point-in-time view. It must not be used as the
   arbitrary-leg evidence path on a 7-day journal; use the streaming
   receive-clock replay without `--at-ms`.
5. **Shard capacity and evidence completeness.** The live v17 checkpoint
   reached 6,372 historical membership tokens, while a current public catalog
   probe observed 2,854 active markets / 5,708 active legs. ADR-078 separates
   historical membership from current subscriptions and retires exact-closed
   conditions from live shards; readiness gates on
   `peak_subscribed_tokens <= 240 * 25 = 6,000` and requires
   `shard_capacity.evidence_complete=true` with
   `retirement_failed=false`. A failed task drain keeps undropped handles in
   the failed topology and stops the run; it must not look like a successful
   replacement. Do not hide a shortfall by dropping newly admitted legs or
   adding unmeasured connections.
6. **Clock and journal-segment limits.** Exchange-clock replay is diagnostic,
   not PIT-safe; receive-clock replay is the default evidence path. Coverage
   and replay can read explicitly ordered same-session segments when only the
   final part carries `SessionEnd`; `finalize_full_window.sh` and
   `simulate-portfolio` remain single-file paths. A restarted process starts a
   new session and cannot be concatenated into the same seven-day chain.
7. **Private boundary.** Exact own queue, private order lifecycle,
   cancel/replace confirmations, private fee receipts, and PnL remain
   `DATA_BLOCKED`, `PNL_PENDING`, and `NO-GO`.

## Post-run commands

The finalizer requires a prebuilt immutable binary; it does not build from a
dirty worktree. Set `POLYWEATHER_COLLECTOR_BIN` to the release that collected
the journal (or to the reviewed scanner), and run:

> The paths below are the historical v17 diagnostic commands. They must not be
> used to issue an `MM_BACKTEST_READY` verdict for v17. Its old manifest has no
> `profile_sha256`, so the current finalizer refuses it as diagnostic only.
> Rebuild the finalizer against the new run's immutable binary and session id;
> the current collector writes the profile hash into the manifest and coverage
> reports.

```bash
SESSION=fd40d4262b7f4400bec577a7f28f11af
RAW=data/rust/full-v17/weather/$SESSION
BIN=data/rust/bin/ed0864e9-2b3a885b/polyweather-collector

rust/collector/scripts/finalize_full_window.sh \
  "$RAW/events.jsonl.gz" "$SESSION" data/rust/full-v17-final \
  '<token-a>:sell:<maker-price>:<size>' \
  '<token-b>:buy:<maker-price>:<size>' \
  "$RAW/postrun-resolutions.json"

# Or run the explicit stages:
$BIN resolution-sweep --events "$RAW/events.jsonl.gz" \
  --out "$RAW/postrun-resolutions.json" --proxy socks5://127.0.0.1:10808
$BIN coverage --events "$RAW/events.jsonl.gz" \
  --profile rust/profiles/weather.toml \
  --resolutions "$RAW/postrun-resolutions.json" \
  > "$RAW/coverage-pre-denominator.json"
$BIN denominator-sweep --events "$RAW/events.jsonl.gz" \
  --coverage "$RAW/coverage-pre-denominator.json" \
  --postrun "$RAW/postrun-resolutions.json" \
  --out-export "$RAW/denominator-trade-export.json" \
  --out-attested data/research/rust_collector/full_7d_v17_attested_denominators.json \
  --proxy socks5://127.0.0.1:10808
$BIN coverage --events "$RAW/events.jsonl.gz" \
  --profile rust/profiles/weather.toml \
  --denominators data/research/rust_collector/full_7d_v17_attested_denominators.json \
  --resolutions "$RAW/postrun-resolutions.json" \
  > data/research/rust_collector/full_7d_v17_coverage.json
```

Every fill must remain `own_fill_exact=false`; the execution report's `cash`
is gross proceeds, not equity; PnL remains `PNL_PENDING` and production
remains `NO-GO`.

Keep the raw journal and denominator export under `data/rust/`; they are not
committed. A `DATA_COMPLETE` or `MM_BACKTEST_READY` badge is emitted only by
the evaluator against the completed journal; do not label it from file sizes or
elapsed time.

Nothing in this handoff authorizes private API access, signing, order
submission, or a production deployment.
