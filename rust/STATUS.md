# Implementation status

Status date: 2026-12-09.

## Source update 2026-12-09 (ADR-089)

A second independent review found and closed nine fail-open or mechanically
broken evidence paths. `ExecutionReport` now carries the journal session and
explicit submitted/partial-fill/cancel/replace/fee-schedule/latency evidence;
the finalizer requires all of it and a positive `PM_PORTFOLIO_LATENCY_MS`.
`launch-decision` now refuses an unverified journal or a `pilot_pass=true`
report whose status is not `DATA_COMPLETE`/`MM_BACKTEST_READY`, and the
pilot-to-7d script binds the pilot coverage to the current session and mtime.
Readiness now requires explicit `parse_errors=0`; catalog rows with a
conditionId require explicit `active`/`closed`, and missing `acceptingOrders`
defaults to false. An unexpired touch mismatch at end of stream is promoted,
cross-shard sequence numbers no longer overwrite newer timestamps, and the
attested-denominator hash binds both counts, session, window, observed time,
and the export/post-run digests. The finalizer also re-hashes the current
export and post-run files and cross-checks their counts.

Verification: `cargo fmt --all -- --check`, `cargo clippy --all-targets -- -D
warnings`, and `cargo test --all-targets` pass with 472 tests. This is source
verification, not a completed window.

## Current verdict 2026-12-09 (ADR-090)

There is no active collector and no candidate MM window. The full active
weather route is stopped after measured failures at both the capacity and
continuity layers:

- v18 admitted 5,846 legs, recorded `activity_infeasible=true`, 33 shard
  rebalances, 85 reconnects, 1,551 legs unready at the end, 215,831 public-hash
  mismatches, and 26,013 sequence-gap events. Verdict: `DATA_BLOCKED`.
- A `shard_size=50` canary failed with `activity_infeasible=true`, 13
  rebalances, 2,279 legs unready at the end, 146,760 hash mismatches, and
  WebSocket resets. Verdict: `DATA_BLOCKED`.
- A `min_volume_24h=1000` `LIQUID_SUBSET` canary (532 peak legs) passed the
  capacity gate but still had 109,693 hash mismatches, 683 sequence-gap
  events, 230 legs unready at the end, and one failed REST repair. Verdict:
  `DATA_BLOCKED`; it is not full weather and not MM-ready.

The 2026-12-09 catalog scan measured 2,922 active weather markets / 5,844 legs.
The tested volume ladder was 1,069 / 2,138 at `min_volume_24h=100`, 263 / 526
at `=1000`, and 3 / 6 at `=10000`. Capacity is not the only blocker: the
public feed has no exchange sequence, and the public-hash/BBO fallback does
not verify every applied book event even on the liquid subset. We are pivoting
to target/behavior and diagnostic market-structure research rather than
continuing shard tuning.

The historical v17 process was stopped cleanly with SIGTERM and its raw journal
was retired with the other historical journals. Its final status, manifest,
compact coverage evidence, and hash are retained under
`data/research/rust_collector/retired_raw/`. It remains historical
`DATA_BLOCKED` evidence because its old binary predates the hard connection
budget and the current continuity gates.

Full feasibility analysis: `docs/MM_DATA_FEASIBILITY_2026-12-09.md`.
Cleanup reduced `data/rust/` from 361 MB to 160 MB by removing 17 unreferenced
historical binaries, smoke output, and transient monitor/timing/error logs;
referenced binaries and compact pilot evidence remain. A second cleanup
removed 134,860,557 bytes of stale legacy Python runtime state, raw HTTP cache,
orphan startup streams, and generated Python/pytest caches. `data/tape` remains
about 3.5 GB because current target/universe research still reads it; it is not
an MM-ready L2 tape. There is no active collector process, tmux session, cron
job, or weather LaunchAgent.

## Historical verdict (v17, DATA_BLOCKED, 2026-12-07)

- **Source update 2026-12-08 (ADR-085/087/088):** every evidence-producing
  replay/coverage/execution library entry point now requires an explicit
  `ContinuityPolicy`; `exchange_sequence_required` is a real sequence gate,
  and execution refuses books with an unconfirmed touch mismatch or without
  verified public hash/BBO evidence under `public_hash_bbo_resync_v1`.
  Missing catalog, post-run resolution, append-error, or independent
  denominator evidence is now classified `DATA_BLOCKED` rather than merely
  `DATA_INCOMPLETE`. Evidence scripts require an immutable
  `POLYWEATHER_COLLECTOR_BIN`, reject `target/` paths, verify `build-info`,
  bind the pilot scan/profile/launch/collector manifest to the same binary and
  git commit, and expose no old-resolver launch exception. ADR-088 also reads
  and hashes profile text in one operation, scans an immutable APFS clone and
  refuses the result unless its SHA-256 is byte-identical before and after the
  scan, rejects mismatched session/schema/verification/readiness state, labels
  explicit unverified post-run scans separately, and refuses a same-size
  scan-input mutation. The coverage hot path now uses O(1) counter and health
  projections instead of cloning full book depth and recomputing population
  gauges on every event; the pre-fix v15 scan had consumed 3,925 seconds
  without finishing before it was stopped for this fix. The scan directory also
  carries the source `status.json`/`manifest.json` siblings so append-error and
  shard-capacity evidence survive immutable-clone scanning.
  This is source hardening; it does not make any existing run MM-ready.

- **Source update 2026-12-08 (ADR-080/084):** the current source adds a
  fail-closed `public_hash_bbo_resync_v1` continuity basis for the public
  feed's `sequence: null` shape. It reconstructs the exchange orderbook-summary
  SHA-1 for every applied snapshot and delta, requires the exchange BBO to
  match, and requires at least one successful non-empty full-depth REST repair
  whose snapshot was durably applied, with at least one non-initial periodic
  applied repair and zero failed repairs. An initial REST anchor runs before
  the first websocket frame so the missing hash context (`last_trade_price`,
  `neg_risk`, `version`, minimum size) is available point-in-time. A
  tick-size/minimum-size/neg-risk change requires a later verified event, and
  execution refuses unverified books under the fallback policy. ADR-082/083
  make the same policy apply to the standalone `replay` CLI and finalizer,
  distinguish structural `ready` from `execution_ready`, reject contradictory
  catalog-complete evidence, require applied REST snapshots to be genuinely
  applied and policy-usable, and require both local receive and exchange clocks
  to pass the simulated order-arrival gate. It does not claim exact exchange sequence,
  private own queue, or exact own fills. v17 predates this change; no completed
  run has used it yet, so no `MM_BACKTEST_READY` evidence exists.

- **Source verification 2026-12-08 (ADR-080/084):** `cargo fmt --all -- --check`,
  `cargo clippy --all-targets -- -D warnings`, and `cargo test --all-targets`
  passed with 454 tests. New tests cover catalog admission ordering,
  contradictory catalog-complete evidence, empty/unbacked/initial-only REST
  repair evidence, unverified snapshot repair-backing refusal, public-hash
  finalizer branches, initial tick/metadata hash-context changes, execution
  refusal of unverified books, replay profile policy, and a current public REST
  hash sample. These are source-level tests, not a completed-window
  `MM_BACKTEST_READY` claim.

- **Current-source replay audit (2026-12-08):** the current release
  replayed the archived v15 journal (`89,856,057` records) with
  `--clock receive`; the report is
  `data/research/rust_collector/2026-12-08_v15_current_source_replay.json`
  (SHA-256 `d244bc49aefd2b3f0665915140ffd57d9596cedfef1f3d527463d46a5d618061`).
  It is `pit_safe=true` and `journal_verified=true`, but the selected old leg
  ends `execution_ready=false`/`repair_required=true` because the historical
  journal predates the complete public hash context. This is correct
  fail-closed behavior, not a completed-window replay pass. The post-ADR-088
  candidate at commit `a49343ff` reproduces that arbitrary-leg replay at
  `data/research/rust_collector/2026-12-08_a49343ff_v15_arbitrary_leg_replay.json`
  (SHA-256
  `4913e9359182025e81bd7a002778759a8fe95cd63b87fcc41ef8fb0be7d5c7b8`) and
  refuses a two-leg portfolio simulation on the same journal because the book
  requires a full-depth repair snapshot. The final `b7eadf92` candidate records
  the same optimized coverage, arbitrary-leg replay, and portfolio refusal at
  the corresponding `b7eadf92` research-evidence paths.
- **Source verification 2026-12-08 (ADR-085/087):** `cargo fmt --all --
  --check`, `cargo clippy --all-targets -- -D warnings`, and `cargo test
  --all-targets` passed with 455 tests after the typed-policy, immutable-binary,
  readiness-classification, finalizer-provenance, and scan input-binding
  changes. The tests include unsequenced-policy rejection, pending-touch
  execution refusal, replay policy mismatch rejection, mutable-binary script
  refusal, collector-manifest binary binding, and rejection of coverage output
  whose journal size, profile SHA, or scanner git provenance differs from the
  selected scan inputs.
  These remain source-level checks, not a completed-window
  `MM_BACKTEST_READY` claim.

- **Source verification 2026-12-08 (ADR-088):** `cargo fmt --all --
  --check`, `cargo clippy --all-targets -- -D warnings`, and `cargo test
  --all-targets` passed with 462 tests after profile-byte provenance, immutable
  clone scanning, post-scan SHA-256 checks, scanner git binding, schema/session
  checks, explicit unverified labeling, and O(1) coverage health projections.
  These remain source-level checks, not a completed-window
  `MM_BACKTEST_READY` claim.

- **Live v17 sibling-health check (2026-12-08):** the final `53e5c9de` candidate
  rescanned v17 with the updated immutable scan directory and recorded
  `data/research/rust_collector/2026-12-08_53e5c9de_v17_window_snapshot_with_health.json`
  (SHA-256
  `42477d44f6a7b91ca219f4d9d839bdcf0e17a2384bf9a8265e9ddc571de8fad2`).
  `collector_append_errors=0` now survives clone scanning; the legacy v17
  status has no shard-capacity object, so `shard_capacity_ok=false` remains.
  The snapshot is still `DATA_BLOCKED` and is not pilot evidence.

- **Live v17 diagnostic snapshot (2026-12-08):** the final candidate
  `0509e7f6` scanned a read-only APFS clone of the running v17 journal
  (`data/research/rust_collector/2026-12-08_0509e7f6_v17_window_snapshot.json`,
  SHA-256
  `4c54c4df82bd511559ccaae06113233fe0d3b810c9dca60d460984a3d3b24e7c`) in
  214.01 seconds. It is `IN_PROGRESS_NOT_COMPLETE`/`DATA_BLOCKED`: 6,406
  admitted legs, 584 never-ready legs, 9,751 gaps, 370,881 cross-shard
  unmatched deltas, 1,421,334 reconnects, and zero execution-ready tokens under
  the public-hash policy. The live status also reports repeated websocket HTTP
  429 handshakes. v17 remains historical diagnostic evidence only.


- **Post-ADR-087 clean-build candidate (2026-12-08):** commit
  `a70c9c4aa29c0264ef8498ae49b2551ec8c4a8c1` built
  `data/rust/bin/a70c9c4a-c3a71df3/polyweather-collector` with `git_sha`
  `a70c9c4a`, binary SHA-256
  `c3a71df3d634f1b575a9ca08f508b52d24274b6f962d063b244740d4279739da`
  (12,815,912 bytes). The binding record is
  `data/research/rust_collector/2026-12-08_post_adr087_candidate_build.json`.
  It was built from a clean worktree after 454 passing tests. It has not been
  launched; the active v17 process and its `DATA_BLOCKED` evidence were not
  touched.

- **Current source release (2026-12-08):** clean commit `39c593ae` builds
  `data/rust/bin/39c593ae-bee22e6c/polyweather-collector`, SHA-256
  `bee22e6c8e73e2541d134092cb4f483091e6e374f736a3e3489d9ccb1b2f2ab8`.
  This is the candidate binary for a fresh post-ADR-084 run; it is not the
  running v17 binary and has no completed-window evidence yet.

- **v17 is the active seven-day public-data run.** Session
  `fd40d4262b7f4400bec577a7f28f11af`, output `data/rust/full-v17`, started
  2026-12-07 11:22:03 CST, expected end 2026-12-14 11:22:03 CST. PID `37155`,
  tmux `polyweather-full-7d-v17`, monitor `polyweather-monitor-7d-v17`.
  The release binary is
  `data/rust/bin/ed0864e9-2b3a885b/polyweather-collector`, SHA-256
  `2b3a885bf5a38750dc4786dea0ba0feafc59d8922d9259c0f9c49a981814ce41`,
  built from clean commit `ed0864e9` (`git_sha=ed0864e9`). At launch the
  repository HEAD was `a9b7549e`; it contains only documentation/evidence
  commits after the build, so the running binary and its provenance are
  unchanged. The current source includes ADR-075, ADR-076, ADR-077, ADR-078,
  ADR-079 and ADR-080 hardening, but it is not in the running binary until a
  manual rebuild/restart. It is the
  only collector running; there is no cron job and no weather LaunchAgent.
  The running binary predates the hard websocket-shard bound, ADR-078
  subscription retirement, and ADR-079 evidence gates, so this v17
  session is diagnostic `DATA_BLOCKED` evidence and cannot be promoted to
  `MM_BACKTEST_READY` merely by reaching its scheduled end.
- **v17 30-minute point-in-time snapshot (`DATA_BLOCKED`, not final):**
  `data/research/rust_collector/2026-12-07_v17_initial_30min_snapshot.json`
  5,095,235 records / 548,258,877 compressed bytes, 4,634 admitted legs,
  4,568 tokens holding a replay-cache ready book, and 75 admitted-leg
  coverage records unusable at the instant (the two counters use different
  denominators; do not subtract them). `leg_ready_fraction=0.994897...`,
  `minimum_leg_ready_fraction=1`, `replay_fidelity_pass=false`,
  `journal_verified=false` (APFS clone of a running journal), and readiness
  `DATA_BLOCKED`. It is diagnostic evidence only, not a completed-window
  denominator.
- **v17 4h30 point-in-time snapshot (`DATA_BLOCKED`, not final):**
  `data/research/rust_collector/2026-12-07_v17_4h30_inprogress_snapshot.json`
  (checkpoint SHA-256 `3515c03e1c6eb17e75ab197fdb4c743a3ad7352f7a5cacdfea1a26703feb0312`)
  is a hash-bound APFS clone of the live journal at 15:56 CST
  (`source_sha256=ebf4b032...`, 4,640,628,814 bytes). It covers 42,917,816
  records and 6,064 admitted legs, but 250 admitted legs are unready at the
  instant and 242 never held a usable book while active;
  `leg_ready_fraction=0.9890068`, `minimum_leg_ready_fraction=0`,
  `replay_fidelity_pass=false`. The clone has no `SessionEnd` and was read
  with `--allow-unverified-journal`; it is diagnostic evidence only.
- **v17 live health checkpoint (`DATA_BLOCKED`, 20:08 CST):**
  `data/research/rust_collector/2026-12-07_v17_8h_live_health_checkpoint.json`
  (SHA-256 `75a18897865c15b9e7b983bf0124fcd0aae643de0741ad95d9e041c364dcd6d4`)
  records 43,301,865 events, 6,372 registered tokens, 5,598 ready tokens,
  774 unready, zero append/parse errors, and repeated HTTP 429 websocket
  handshakes from shard IDs far above the measured 240-connection budget.
  This is the unbounded old planner's failure mode fixed by ADR-075. The same
  checkpoint also exceeds the measured `240 * 25 = 6,000` token capacity;
  ADR-076 makes that infeasibility explicit and readiness-blocking.
- **Live launch checkpoint (2026-12-07 ~14:54 CST):** the active session has
  ~34.9M journalled events, 5,822 registered tokens, 5,815 ready tokens,
  `append_errors=0`, `parse_errors=0`. This is runtime health, not readiness.
- **v16 startup finding (superseded, ADR-072):** v16 admitted 4,700 legs but
  left 22 never ready. The batch `/books` repair response omitted those token
  IDs on every retry, while an individual public request for one of them
  returned a full-depth book with bids and asks. The repair loop was retrying
  the same batch three times. ADR-072 retries omitted tokens in chunks of four
  and merges the recovered books. v17, built from clean commit `ed0864e9`,
  reached 4,634/4,634 ready legs with zero append/parse errors and a clean
  last_error at its first live check.
- **v15 11h49m measurement (superseded, DATA_INCOMPLETE):** session
  `677480bdb5f34edaaa64a09740d03fbf`, ended with a clean interrupted
  `SessionEnd`, 9.883 GB compressed, 89,856,057 records. The full scan found
  `leg_ready_fraction=0.9989549`, `minimum_leg_ready_fraction=0.9984677`
  (both above 0.995), `max_startup_latency_ms=27,282`, `never_ready_legs=0`,
  `unready_at_end_legs=0`, `max_short_leg_unready_ms=25,678`,
  `unresolved_gap_seconds=39`, `touch_mismatch_fraction=0.0018621`,
  `replay_pass=true`, `replay_fidelity_pass=true`, 1,120 exact-settled legs,
  24,961 public trades, and 560/560 self-consistent lifecycle closes.
  Delivery latency was 99.8084% within 5 s, with 0.000703% at least 60 s late;
  both ADR-068 gates pass. The run is **not** a completed window: it is
  11h49m and it recorded one external Gamma outage from 04:59:21 to 05:23:53
  CST (48 failed polls, maximum complete-poll gap 1,472,447 ms), so the
  120-second catalog-observation gate fails and the verdict is
  `DATA_INCOMPLETE`. Storage measured 20.08 GB/day compressed
  (`projected_7d_bytes=140,589,712,277`). An arbitrary-leg receive-time replay
  covered all 89,856,057 records with receive-clock replay and ended
  `pit_safe=true`; a two-leg Denver
  portfolio replay submitted two orders but only one leg filled (three partial
  maker fills, 19.84 of 100 shares), with queue-ahead consumption, inventory,
  zero maker fees and `own_fill_exact=false`. Cancel/replace and settlement
  were covered by tests, not exercised by that portfolio command; it is not a
  completed two-sided hedge. Evidence is committed under
  `data/research/rust_collector/2026-12-07_v15_11h49m_*`.
- **v14 81m measurement (superseded):** the whole-interval activity plan
  (ADR-070) kept the global latency gates but still produced 71 watchdog
  reconnects and 8 rebalances in 81 minutes. The last rebalances were still
  moving shards every ten minutes, and single-token shards that could not be
  split were recreated repeatedly. That measurement is the reason for
  ADR-071.
- **ADR-071 fix (commit `6ad21e3d`, hardened in `ed0864e9`):** shard planning
  now uses a rolling five-minute window of ten-second per-token peak buckets
  (800 book-delta records per 10 s hard ceiling, 480 packing target), checks
  every 30 s, requires two consecutive over-limit checks, retires at most 24
  shards per check, and latency-splits a shard only after two watchdog trips
  in 30 minutes. A single-token shard is never re-created by the latency
  splitter because it cannot be split. Rebalances are journalled before any
  shard is stopped, fail closed on a journal append error, drain retired
  tasks concurrently before replacements subscribe, and re-plan latency and
  activity offenders in separate groups.
- **Current-source regression scan of the v15 journal:** clean release
  `692d9e9c` (`binary SHA-256 38580b0e...`) scanned all 89,856,057 records and
  reported `future_observed_events=1120`, `shard_rebalances=271`,
  `collector_append_errors=0`, `heartbeat_ready_mismatch=false`, and replay
  fidelity true. It remains `DATA_INCOMPLETE` because the historical run has
  a 1,472,447 ms catalog gap, no post-run resolution sweep, no independent
  trade/lifecycle denominator, and only 11h49m duration. Evidence:
  `data/research/rust_collector/2026-12-07_v15_11h49m_current_source_coverage.json`
  (SHA-256 `32f3f9cb272d5bb2e833bba61c13b94532242288559615a7cef5b14b811a9a8b`).
- **v15 stability evidence:** 271 total rebalances retired 485 shards and
  created 1,082 during the first hours, then decayed to 3-6 per hour and
  none after 10:42 CST; watchdog reconnects stopped after 00:30 CST. The
  layout eventually carried roughly 500 live shards. The v14 reconnect churn
  (0.88/min) fell to 26 reconnects in 11h49m (0.037/min).
- **Current-source hardening (ADR-073/074/075/076/077/078/079, not in the running v17 binary):**
  catalog keyset truncation and repeated pages fail closed; the measured
  websocket connection budget is hard, including new-listing merges;
  membership epochs are schema/session/sequence/observation-time validated and
  atomic; coverage and replay share lifecycle time rules; persisted gap
  sequence evidence survives replay; late gaps retroactively trim ready time;
  tick/minimum metadata and exact settlement provenance are validated;
  execution requires membership admission and reports resting orders; negative
  delivery latency blocks readiness; evidence/manifest directory fsync errors
  propagate; `shard_capacity` requires complete evidence, records token and
  activity infeasibility in status/manifest, and blocks readiness; exact-close
  retirement keeps `membership_tokens` separate from `peak_subscribed_tokens`
  and retains an undropped failed topology; lifecycle state identity rejects
  stale retirement after a newer Active observation; readiness requires a
  recognized proven continuity basis (exchange sequence or verified public
  hash/BBO plus REST resync); finalization binds the profile and every stage
  artifact by SHA-256, refuses a non-`MM_BACKTEST_READY` readiness object, and
  requires `portfolio_complete` with exact settlement evidence, fewer than two
  filled legs being a failure, and any `own_fill_exact=true` claim refused;
  any sequence-bearing invalidation records a repair floor; post-close repairs
  cannot invalidate a clean active window; future feed timestamps are
  rejected; journal metadata and fee schedules are validated; post-run
  evidence is bound to exact journal bytes; same-session journal segments can
  be read when only the final part is terminal. Journal schema v2 keeps legacy
  v1 readable. Append-error health, final-heartbeat readiness,
  task-drop-before-replacement, exact-close condition-level retirement with
  membership preserved, timed cancel/replace, settlement-aware portfolio
  completion, and execution trade deduplication remain covered by tests.
- **Verification (current source, not the running v17 binary):**
  `cargo fmt --check`, `cargo test --all-targets` (429 passed, 0 failed),
  and `cargo clippy --all-targets -- -D warnings` all pass. Historical
  verification at release commit `ed0864e9` was 326 tests.
- **Remaining truth:** no 24-hour or seven-day window has passed every gate.
  The active v17 binary cannot qualify. A manually rebuilt post-ADR-081 run can
  use the verified public hash/BBO plus REST-resync basis when the public feed
  sends `sequence: null`, but the final evidence must prove every applied
  snapshot/delta hash and BBO, zero hash mismatches, and successful REST
  repairs. A candidate still needs a fresh independent denominator sweep,
  post-run Gamma resolution evidence, final coverage, arbitrary-leg
  receive-time replay, settlement-aware multi-leg portfolio replay, measured
  storage/retention evidence, and a clean binary-provenance check. Until then
  the verdict is `DATA_INCOMPLETE`/`DATA_BLOCKED` as appropriate, never
  `MM_BACKTEST_READY`. Private lifecycle, exact queue position, private
  fills, cancel/replace confirmations, private fees and private resolution
  timestamps remain `DATA_BLOCKED`; PnL remains `PNL_PENDING`; production
  remains `NO-GO`.

## Historical detailed verdict

- **24h pilot policy gate (v4, historical output):**
  `df16ff5b45364a08b6af073ca71beab4` scanned by v4 at `git_sha=47b2ec2`
  produced `DATA_COMPLETE`, `pilot_pass=true`, `mm_pass=false`. The journal
  has no `SessionEnd`; current-source `downgrade_unverified_readiness` would
  reduce it to `DATA_INCOMPLETE`, so this is a historical launch decision,
  not current pilot or MM evidence. The only readiness reason in that
  historical output is
  `full duration 86475003ms is below 7d`. Key facts: 7,378
  admitted/metadata-complete legs; `minimum_leg_ready_fraction=0.9989574188`;
  `max_short_leg_unready_ms=37,115`; `max_startup_latency_ms=37,545`;
  `unresolved_gap_seconds=61`; `touch_mismatch_fraction=0.0010774224`;
  `trade_coverage=0.9947169956`; lifecycle 887/887; `settled_legs=172`;
  `replay_pass=true`; `replay_fidelity_pass=true`. The journal has no
  `SessionEnd`, so `journal_verified=false`; this is the pilot gate used for
  the 7-day launch, not a completeness proof.
- **Strict cross-shard audit (v5, binary `git_sha=57c43f2`):**
  the same historical journal, with the ADR-049 reorder buffer, reports
  `DATA_BLOCKED`: 21,457 cross-shard delta contents never found on the owning
  stream (the old binary's dual-subscription residual), leaving **1 active
  admitted leg** ending `repair_required`. This is the honest residual in the
  historical journal; it does not change the already-issued v4 launch
  decision, but it means the 24h journal is not perfectly replay-complete.
  Evidence: `data/research/rust_collector/2026-12-06_pilot_24h_strict_cross_shard_coverage.json`
  (SHA-256 `4d49a21d2d5d2e36e457a20326053343742682e398f61135e7d06cfc6a575ee3`).
- **Historical corrective seven-day run (v2, superseded by ADR-066):** session
  `127b81dec8e94ca3b5a36cf7a0f49083` ran from epoch `1796530032`
  (2026-12-06 12:07:12 CST) and was stopped at 15:43 CST after 3h36m because
  its pre-audit binary has no `CatalogPollEvent` and therefore cannot prove
  catalog completeness. It used code commit `7741327`; the binary SHA-256 is
  `fcd6d60c7ea683ea10f687b1b8fe9da5c5287946b3f02a85b9a9aee7ce73e982` and
  reports `git_sha=unknown` (built at 11:59:26 CST from the uncommitted
  ADR-059 worktree before commit `7741327` landed at 12:00:48 CST). Launch
  provenance is recorded in
  `data/research/rust_collector/2026-12-06_full_7d_v2_launch_provenance.json`
  (SHA-256 `c959022b0c48dd10c10f6b255f0f9b0588aa1abcbefef3eb41e7e4afab2fff04`).
  ADR-061 recorded this as the sole provenance exception; ADR-066 supersedes
  the run, not the exception record. The journal is
  `data/rust/full-v2/weather/127b81dec8e94ca3b5a36cf7a0f49083/events.jsonl.gz`
  (3.87 GB at stop). It has no terminal `SessionEnd`, no manifest, and a stale
  `status.json` reporting `running`; every scan must use
  `--allow-unverified-journal`, and it is `DATA_INCOMPLETE` rather than a
  completed window. At the 12:09 CST startup check it had
  `append_errors=0`, `parse_errors=0`, 250,206 events, and 4,652 ready /
  4,652 registered tokens. The final hash-bound checkpoint is
  `data/research/rust_collector/2026-12-06_full_7d_v2_final_checkpoint.json`
  (SHA-256 `8676b0f9ff0c8efc51666a70538665e724df7d5b6b1021051cc8f1893e7b5be4`);
  its 172-second scan covered 37,389,790 records and returned
  `DATA_INCOMPLETE` with reasons including `no complete catalog observation`
  and a 12,951,517 ms catalog gap.
- **V2 smoke coverage/replay checkpoint (2026-12-06 12:39 CST):** a
  hash-bound APFS clone (464,720,156 bytes, SHA-256
  `ca9573031f388164397be252848bf6d507dcd4842c6225e066247ad6f1831fc3`) was scanned 32 minutes into the run. It reports
  `DATA_INCOMPLETE` (not `DATA_BLOCKED`) only for duration,
  independent-denominator, lifecycle, and settled-leg reasons: 4,652/4,652
  admitted/metadata-complete legs, `unready_tokens=[]`, `never_ready_legs=0`,
  pooled leg-ready fraction `0.9936814069`, `minimum_leg_ready_fraction=1`,
  100 disconnected gaps / 1 reconnect, `max_gap=2s`, and zero cross-shard
  unmatched deltas. An arbitrary-leg receive-time replay of the same clone
  scanned 4,487,931 records and ended with a ready full-depth book (13 asks /
  1 bid, version 1623, no token gap). Evidence:
  `data/research/rust_collector/2026-12-06_full_7d_v2_smoke_evidence.json`
  (SHA-256 `389d4b692ce40dd0d811625f653b5b2a15ee971eee4ec0af3d3c4611d619e9fd`).
  This is a point-in-time smoke test, not a completed-window or MM-ready claim.
- **Historical interrupted run (not a completed window):** the first supervised
  attempt, session `6932bf6122014a95992324a1f452120d` (output
  `data/rust/full`, old binary at `git_sha=47b2ec2`, PID 3145), ran for 11h51m
  and was stopped after six active books stayed in `repair_required` because
  the old all-or-nothing `/books` repair discarded every returned full-depth
  book whenever one requested token was omitted. A manual public `/books`
  probe returned all six books, proving the defect was client handling rather
  than unavailable public data; ADR-059 fixes it. The interrupted journal has
  no terminal `SessionEnd`, no manifest, and a stale `status.json`. It remains
  ignored historical raw evidence and is never counted as one of the seven
  days.
- **Historical 11h51m pipeline evidence:** the interrupted session's 10.17 GB
  point-in-time clone (96.50M records, scanned 2026-12-06 10:47 CST) was
  explicitly `IN_PROGRESS_NOT_COMPLETE`: 5,840 admitted legs, 561 observed
  condition closes, `never_ready_legs=0`, `unready_at_end_legs=6` (active
  Miami, Etna and Denver legs in `repair_required` at the instant), leg-ready
  fraction `0.9972661095`, minimum long-leg ready fraction `0.9952026815`,
  `max_startup_latency_ms=32,833`, `unresolved_gap_seconds=118`, 11,880
  disconnect gaps / 239 reconnects, touch-mismatch fraction `0.0019713580`,
  replay pass true, and replay fidelity false solely because of those six
  transient states. The in-progress independent re-sweep found 22,378 expected
  public trades against 22,256 observed (`trade_coverage=0.9945482170`) and
  561/561 independent lifecycle closes. This validates the denominator and
  replay pipeline above threshold but is not a completed-window verdict and is
  not evidence for the v2 session. Evidence:
  `data/research/rust_collector/2026-12-06_full_7d_11h51_independent_denominator_check.json`
  (SHA-256 `d04268dbb2150d7c4488b0b4fea24d6d3782e0c69b3c6b72cc62e33b33987f5e`);
  attestation SHA-256
  `0a85d0acc42ce505a366d6b6aab7c5cfc50753ecc008a94ec1fbc1f9b20d0e28`.
  Storage growth measured ~20.59 GB/day compressed, with a 7-day projection
  ~144.15 GB. A live catalog reconciliation found 2,359 current active
  conditions / 4,718 legs, exactly the 5,840 admitted legs minus two legs for
  each of the 561 closed conditions; all current legs were present in
  append-only membership. The event-time snapshot still showed `settled_legs=0`
  because it did not load postrun evidence; the rebuilt ADR-058 resolution
  sweep covers all 2,920 admitted conditions and found 561/561 in-window closed
  conditions with exact Gamma settlement (572/572 including 11 closes after the
  snapshot window). These counts remain historical pipeline evidence.
- **Badges:** private lifecycle/queue/fees `DATA_BLOCKED`, PnL
  `PNL_PENDING`, production `NO-GO`. `MM_BACKTEST_READY` is not claimed.

## Completed layers

- Generic profile config under `rust/profiles/`; the core does not hardcode
  weather.
- Public Gamma catalog pagination; every active condition and every outcome
  leg is admitted by default for the weather profile, including active
  conditions temporarily not accepting orders. Missing tick/min-size values
  are enriched from the public CLOB market endpoint; missing fee schedules
  remain unknown unless Gamma explicitly disables fees.
- Durable `CatalogPollEvent` facts at startup and every poll. A poll is
  complete only when the page is non-empty, untruncated, and free of
  quarantined/conflicting rows; fetch/parse failures are recorded as
  incomplete. Readiness bounds the maximum gap between complete polls
  (120 seconds with the weather profile's 30-second cadence).
- Append-only membership epochs with observed/source timestamps and a separate
  metadata/lifecycle journal. New conditions discovered by catalog polling are
  appended and subscribed without rewriting old membership. Admission
  timestamps are captured after catalog fetch/enrichment, so membership is not
  backdated by network work. Known metadata is reused before retrying the
  public CLOB enrichment endpoint, avoiding repeated blocking requests for the
  same still-missing field.
- Fail-closed read paths: mixed-session journals are rejected by coverage,
  replay, and simulation; invalid snapshot/delta/tick events propagate as
  errors; an unverified journal cannot retain `DATA_COMPLETE` or
  `MM_BACKTEST_READY`; post-run `Missing`/`Invalid` condition rows fail
  resolution evidence and denominator attestation.
- Public CLOB market-channel WebSocket with full aggregated depth, snapshot,
  delta, trade, tick-size, heartbeat, reconnect, and REST `/books` repair.
  The public feed has no per-delta exchange sequence; the collector persists
  the optional exchange hash and BBO, checks reconstructed touch against BBO,
  and performs a full-depth REST reconciliation on the profile interval
  (default 240 seconds). The sequence field remains optional and is enforced
  whenever a source supplies it.
- Bounded connection ramp (`connect_concurrency` + `connect_stagger_ms`).
- Public Data API condition-scoped `takerOnly=true` trade sweeps with opaque
  cursor pagination, a per-condition checkpoint/overlap window, request-rate
  limiting, deduplication, and explicit `TradeSweep` completeness records.
- Public Gamma settlement polling: exact `closedTime`, `umaResolutionStatus=resolved`,
  and exactly one `1` / remaining `0` outcome prices are required. No winner is
  inferred from title, last price, end date, or partial prices.
- Post-run public Gamma resolution sweep (`resolution-sweep`) over every
  admitted condition. The separate `postrun=true` evidence can close coverage
  only at an exact in-window `closedTime` and can settle only with the same UMA
  0/1 rule; it is never inserted into the event-time journal or replay clock.
- Append-only gzip-member session WAL with a SHA-256 hash chain, sequence
  validation, bounded pending buffer, and fsync per compressed member.
  `SIGINT` and `SIGTERM` both take the terminal path that writes `SessionEnd`
  and the manifest; journal/status renames also sync file data and attempt a
  parent-directory fsync.
- Streaming ordered journal reader and replay path over one journal file. A single-leg replay does
  not load or process unrelated book deltas.
- PIT replay by receive time (default) or exchange time (diagnostic), with
  future membership excluded.
- Full-depth book cache with snapshot/delta/gap/generation/REST-repair logic.
  A touch mismatch that persists past the 250 ms debounce is retained as
  `repair_required` evidence rather than fabricated as a hard gap;
  stale/idempotent deltas do not invalidate an existing book. Data readiness
  counts a full-depth book as ready; execution separately refuses
  `repair_required` tokens until a fresh full-depth snapshot clears them.
  Readiness reports the longest single gap segment and a touch-mismatch ratio
  (default max 0.5%).
- Explicit public-L2 queue proxy, multi-leg inventory, latency,
  cancel/replace, partial fills, public fee curve, minimum-size/tick
  enforcement, and exact settlement hooks. Every simulated fill is
  `own_fill_exact=false`. PnL remains `PNL_PENDING`.
- Coverage/readiness evaluator and gzip/storage-growth report. Readiness uses
  maximum unresolved gap per leg, complete trade-sweep evidence, and exact
  lifecycle/settlement denominators rather than a summed startup gap.
- Launch decision exception matching (ADR-042): the current evaluator reason
  `minimum leg ready fraction ...` is eligible for an explicit documented
  operator exception; it is not eligible automatically.
- Independent denominator re-sweep (ADR-041): `denominator-sweep` re-queries
  every admitted condition through the public Data API, filters to the session
  exchange-time window, exports canonical trade identities, and hashes the
  export plus separate Gamma post-run evidence. Coverage ignores Data API rows
  from the collector's pre-session overlap so the numerator and denominator
  describe the same window.
- O(1) session finalization using the writer's successful-append count and
  incremental logical-byte counter; startup and periodic disk-reserve guard
  (`--min-free-gib`). Trade sweeps mark page-cap truncation and cannot report
  a truncated pass as complete. The streaming coverage scan carries raw
  logical-byte counts, so the final report does not decompress the journal a
  second time.
- Settlement de-duplication: once Gamma exact settlement has been recorded,
  the condition is removed from the pending queue and catalog re-observation
  cannot re-queue or re-emit it. The live pilot journal shows the old duplicate
  pattern (36 settled conditions / 5,687 settlement records) and is retained as
  evidence of the defect; the fixed binary will not repeat it.
- Streaming single-leg and portfolio execution replay; the portfolio CLI
  accepts repeated `<token>:<buy|sell>:<price>:<size>` orders and clears
  multi-leg inventory only on exact public settlement.
- Python `BookCache` differential oracle fixture.
- Cross-shard book handling (ADR-049): every applied owner delta records a
  bounded per-token content key; non-owning deltas are held in a five-second
  per-token reorder buffer. An owner copy with the same key removes the
  buffered copy; a buffered copy that never appears on the owner stream is
  counted as `cross_shard_unmatched_deltas` and forces `repair_required`
  instead of being applied out of order. A provably newer cross-shard
  full-depth snapshot may take ownership; equal/older copies are duplicates.
  A lower-generation delta from the owning shard is stale, not a false gap.
  Directly merging the interleaved streams was measured and rejected: it
  produced 6,051,125 merged deltas, 84,711 server-time regressions, a
  240-second maximum gap, and two unusable legs on the 24h preview.
- Resolution polling now rotates through the pending set with a lexicographic
  cursor instead of re-reading the first 20 unresolved condition IDs forever.
  The weather profile polls every 10 seconds. This prevents a closed-but-
  unresolved UMA market from starving later lifecycle/settlement candidates.
  The already-running 24-hour pilot uses the old non-rotating worker and must
  be scanned with that historical limitation stated explicitly.
- Failed periodic `/books` repairs retry up to three times with bounded
  delays before a failure is recorded, preventing a single transient HTTP
  error from consuming a full 240-second resync cycle.
- Partial `/books` repair (ADR-059): `fetch_books_partial` returns every
  observed full-depth book plus the missing token IDs. The repair path journals
  and applies all returned books; only tokens that were already unready are
  errors when missing. A failed snapshot append still removes that token from
  readiness. The historical interrupted run used the old all-or-nothing path;
  every later run, including v7, uses the fixed path.
- Evidence integrity (ADR-036): coverage and replay reports now emit a
  top-level `session_id` resolved from the first journal record (honest `null`
  plus `session_id_note` on disagreement or read failure); every evidence
  write refuses to silently clobber an existing file unless `--allow-overwrite`
  is passed; and `run_collector` takes an exclusive non-blocking `flock` on
  `output_root/<profile>/collector.lock` before the first network call, so a
  duplicate collector fails fast and a crashed one cannot wedge the next run.
- Book reconstruction (ADR-035, corrected by ADR-040): a delta from a
  non-owning shard **never** takes ownership, because the same public-feed
  delta is delivered to every shard and re-applying it would double-count the
  size change. Only a full-depth snapshot may transfer authority. A tick-size
  change revalidates existing levels and raises `repair_required` with reason
  `tick_size_unaligned_levels` when any price is off the new grid; a tick
  change from a non-owning shard is ignored so it cannot advance the owner's
  book clock. Levels are retained as evidence, never rewritten.
- Trade sweeps (ADR-037): trades filtered below the `since_ms` checkpoint are
  counted in `TradeSweepResult::dropped_below_since_ms`, journaled on
  `TradeSweepEvent`, and surfaced via `tracing::warn!` and `last_error` instead
  of vanishing silently. `complete` is unchanged by design.
- Coverage accounting (ADR-040): ready time coalesces into spans instead of
  one interval per event; ready/gap/repair windows are clipped at the
  exchange-time close; lifecycle and settlement closes use their exchange
  timestamps; post-run evidence may tighten an already-closed window; a
  post-close book event cannot bank a gap past the close; applied tick-size
  changes re-derive ready/repair state; and closed books are invalidated before
  the end-of-scan summary. `never_ready_legs` now means never-ready, with
  `unready_at_end_legs` as the replay-fidelity denominator.
- Public-trade identity (ADR-040): rows without a canonical `trade_id` use the
  writer's per-sweep occurrence ordinal and per-payload high-water mark on the
  read side, so two genuinely identical fills are not collapsed into one.
- 429 Rust tests across core, transport, public API, post-run resolution,
  coverage, replay, launch, provenance, and WAL durability (plus the Python
  `BookCache` oracle). `cargo fmt --check` and
  `cargo clippy --all-targets -- -D warnings` are both clean.

## Five-minute post-fix canary

Run `2026-12-03T15:01:52+08:00` to `2026-12-03T15:07:26+08:00` (about 5
minutes), session `6ccdd11928b441cba344a30dbb89653c`, release binary with the
soft touch-mismatch repair gate and 240-second full-depth REST resync.

- 5,772 registered legs / 5,772 metadata-complete legs; 5,751 were ready at
  the final replay scan, with the remaining 21 awaiting the next full-depth
  snapshot after a transient touch mismatch.
- 1,081,794 records: 1,069,090 `book_delta`, 12,018 `book_snapshot`, 598
  public trades, 58 successful periodic `rest_repair`, 16 tick changes.
- 0 lifecycle events; no catalog-absence `Inactive`/`Active` pairs.
- 1,412 touch-mismatch events out of 1,069,090 deltas (0.132%, below the 0.5%
  policy); those are repair signals, not fabricated gaps.
- Replay processed the whole journal in 4.38 seconds with 136 MB peak RSS and
  reached a ready full-depth snapshot for the sampled arbitrary leg.
- Measured storage: 743,589,405 logical bytes / 115,744,651 gzip bytes over
  303.8 seconds; projected 29.96 GB/day. The selected 7-day full-MM policy
  window is therefore about 210 GB, within the host's roughly 320 GB free
  space; the 419 GB 14-day figure remains a diagnostic only.
- Readiness: `DATA_INCOMPLETE`; duration, complete trade-sweep, lifecycle,
  settlement, and 7-day gates remain open. PnL remains `PNL_PENDING` and
  production remains `NO-GO`.

## 4h21 readiness diagnostic

The 4-hour checkpoint initially reported a 96.3% ready-leg fraction because
the coverage evaluator conflated two different things: `repair_required` touch
mismatches and stale/idempotent deltas were being treated as missing-data
gaps. A hash-bound diagnostic captured about 4h21m into the session after
separating those semantics (`2026-12-03_pilot2_4h21_readiness_diag.json`)
reports 89.47B ms active leg-time,
88.90B ms data-ready (0.99366), 65,111 touch-mismatch episodes out of 48.7M
book deltas (0.134%), only `delta_before_snapshot` and
`server_time_regression` gap reasons, 239-second longest gap, and 70 unready
tokens at the snapshot boundary. At 24 hours the startup gaps amortize; the
remaining `repair_required` evidence is kept as a separate execution and
touch-ratio gate. This is still `DATA_INCOMPLETE`, not a pilot pass. The
exact-settlement leg rule is now explicit and covered by a regression test
(ADR-018); the early diagnostic's `settled_legs` value is historical and is not
used as final readiness evidence.

## Portfolio replay checkpoint

`data/research/rust_collector/2026-12-03_portfolio_replay_checkpoint.json`
records a hash-bound point-in-time clone of the live 24-hour pilot journal
(3,185,456,624 bytes, SHA-256
`ba4a0f473e93a546e5c4a01b719e2ec5cc6790f153d1ef71cd23193687c41512`) replayed
through `simulate-portfolio`. The selected Toronto 12°C condition received
fills on both outcome legs: one 5.0 YES sell fill and a 4.15 + 0.85 NO sell
fill, producing `-5` inventory on each leg, `own_fill_exact=false` on every
fill, public maker fees of zero, and `PNL_PENDING`. The scan took 114.8 s at
121 MB peak RSS, proving the streaming portfolio path works on a multi-million
record live journal. It is an in-progress checkpoint, not MM-readiness
evidence; Data API prints can arrive after their exchange timestamp, so fills
reflect receive-order PIT visibility rather than hindsight exchange-time
execution.

## Historical canary evidence

Primary compact evidence:
`data/research/rust_collector/2026-12-03_full_universe_canary.json`.

Full-universe transport/sweep canary (7 min, pre-final fast-gzip):
- 2,259 active conditions / 4,518 legs.
- 1,326,891 records; 4,518/4,518 tokens registered and ready at session end.
- 251 distinct event clusters; 737 canonical Data API trades plus 361 WebSocket
  trade signals.
- One complete condition-scoped sweep: 2,259/2,259 conditions, 2,259 pages,
  289 new canonical trades, zero failures.
- Journal SHA-256
  `48e3d04f2bd3fbf812776845f0ebd230025aa362b2eab36717c30fddaf865201`.
- 790,384,322 uncompressed bytes; 126,758,752 gzip bytes; ratio 0.1604;
  fast-gzip projection 25.6 GB/day. This measurement is historical; final
  compression is gzip level 9.

Final compression/streaming canary (2.5 min):
- 450,826 records; 4,518/4,518 metadata-complete legs; 4,518 ready tokens at
  stop.
- 34,040,916 gzip bytes from 272,591,130 uncompressed bytes; ratio 0.1246.
- 19.8 GB/day on-disk projection; 14-day diagnostic projection 277 GB,
  retained only as a historical storage measurement.
- Streaming coverage scan peak RSS: 137 MB (vs 2.46 GB for the old
  collect-all path).
- Journal SHA-256
  `6d4dabfd454a6ab0833dcf12dacac36a42c776a7d59ffe8808a44178e210b720`.
- Readiness status: `DATA_INCOMPLETE` (duration, complete-sweep, lifecycle, and
  settlement coverage still missing).

Arbitrary-leg replay probe:
- 352,786 input records processed in about 1.7 s with 126 MB peak RSS.
- Target leg reached a ready full-depth snapshot (53 ask levels in the sample).
- Only relevant book/trade events were fed to the replay engine; unrelated
  deltas were skipped.

Exact public resolution probe:
- Closed weather condition
  `0x7e2b222d0aa22c5086058c2a3fa69217a3f6b1073e2287ed11f3ab26753a35d6`
  returned `closedTime=1796253705774`, `umaResolutionStatus=resolved`, exact
  one-zero settlement, and winning token id recorded in the compact evidence.
- This proves the public resolution parser/fetch path; it does **not** prove
  private lifecycle or queue facts.

## Local data inventory

- `data/tape/` is about 3.5 GB of historical target/universe research data
  (`gt*.jsonl`, `trades.jsonl`, `universe_hist.jsonl`, `asset_index.sqlite`).
  It is retained read-only because it supports the existing target research; it
  is not a complete public L2 MM tape, is not used to claim current readiness,
  and is not committed.
- `data/rust/` holds raw runtime journals and checkpoints. These are ignored
  and are never committed. Compact reviewed evidence lives under
  `data/research/rust_collector/`.
- No raw tape is committed. Retention of the raw 24-hour and 7-day journals is
  an explicit operator decision after the compact coverage/replay evidence is
  produced.

## Verification commands

```bash
export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:$PATH"
cargo fmt --manifest-path rust/collector/Cargo.toml -- --check
cargo clippy --manifest-path rust/collector/Cargo.toml --all-targets -- -D warnings
cargo test --manifest-path rust/collector/Cargo.toml --all-targets
python3 rust/oracle/book_cache_oracle.py
cargo test --manifest-path rust/collector/Cargo.toml --test differential
```

Verification at the current source: `cargo fmt --check` PASS, `cargo clippy
--all-targets -- -D warnings` PASS, `cargo test --all-targets` **429 passed, 0
failed**. The historical v2 binary was built before the ADR-060 documentation
commit; its executable bytes are hash-pinned in the launch provenance.

## 24h pilot verdict (session df16ff5b45364a08b6af073ca71beab4)

**Status: `DATA_COMPLETE` for the pilot threshold; `pilot_pass=true`,
`mm_pass=false`. Not `MM_BACKTEST_READY`.** The session ran 86,475,003 ms
(24h) and was killed outside a graceful stop, so the journal has no
`SessionEnd` marker and `journal_verified` is false. The v4 scan is
point-in-time evidence, not a completeness proof.

- 232,452,444 records; 24,708,357,982 compressed bytes; 159,972,999,522
  logical bytes; 688.20 logical bytes/event.
- Measured growth 24,686,927,500 bytes/day; 172.8 GB projected for 7 days and
  345.6 GB for 14 days.
- Authoritative v4 coverage evidence:
  `data/research/rust_collector/2026-12-05_pilot_24h_attested_v4_coverage.json`
  (binary `git_sha=47b2ec2`; SHA-256
  `67e9f5a3dc6abbf819457634d6fac1de2eea77959d7b3c2b133b1c6ffb0e6200`).
- Tracked denominator evidence:
  `data/research/rust_collector/2026-12-05_pilot_24h_attested_denominators.json`
  (SHA-256 `ecb8bf729b183bc73cb540127b874545fc85fe12ff633f51447dbd6de1c13ecf`).
  The raw 21 MB trade export is
  `data/rust/pilot-snapshots/denominator-24h-trade-export.json`; its hash is
  `bc69cc4fc2427f74f91fc341d319d6e8f91cbb43226604600f4a620e96c185c4`.
- v4 facts: `leg_active_ms=455,845,166,252`;
  `leg_ready_ms=455,516,478,358` (99.93% pooled);
  `leg_repair_required_ms=18,756,165`;
  `minimum_leg_ready_fraction=0.9989574188`;
  `max_short_leg_unready_ms=37,115`; `max_startup_latency_ms=37,545`;
  `unresolved_gap_seconds=61`; `never_ready_legs=0`;
  `unready_at_end_legs=0`; `replay_fidelity_pass=true`.
- Independent public trade re-sweep: 52,243 expected in-window trades;
  journal observed 51,967, coverage `0.9947169956` against the independent
  denominator. The scan excluded 2,595 Data API rows from the initial
  overlap that predate the session window; 276 expected rows were not
  observed by the journal. The 0.53% shortfall is above the 0.95 gate.
- Independent lifecycle evidence: 887/887 closes, basis
  `independent_operator_supplied` (from the separate post-run Gamma evidence).
- 13,436 gaps (441 `delta_before_snapshot`, 12,440 `disconnected`, 555
  `generation_change`); 12,123,868 cross-shard delta deliveries were classified
  by content dedup; 233,861 touch mismatches were kept as repair signals, not
  gaps.
- 160/174 complete trade sweeps; 172 exact-settled legs; 5,604 books ready at
  the end; `replay_pass=true`.
- The only readiness reason is `full duration 86475003ms is below 7d`.
- Typed launch decision:
  `data/research/rust_collector/2026-12-05_pilot_24h_v4_launch_decision.json`
  (SHA-256 `a4eb2601a38a458a26e982ff23f7cf0c429f9399e1b8b9501388a957e315d75f`):
  `START_7D`, `pilot_status=DATA_COMPLETE`, `allow_exception=false`,
  `pnl_status=PNL_PENDING`, `production=NO-GO`.
- The pre-ADR-040 scan, the ADR-040/041 intermediate scans, the old
  `2026-12-05_pilot_24h_attested_coverage.json`, and the old
  `2026-12-05_pilot_24h_launch_decision.json` are retained as history. Their
  `DATA_INCOMPLETE`/`BLOCKED_PILOT_GATE` verdicts and 0.8447 worst-leg figures
  are superseded and must not be cited as current.
- **Delivery-latency evidence.** v15's 11h49m committed coverage is the
  current full scan: 99.8084% of book deltas within 5 s and 0.000703% at
  least 60 s late, so both ADR-068 gates pass. v17 is an old-binary
  diagnostic; a new post-ADR-081 run must reproduce the distribution and
  also report `gap_reason_counts.latency_watchdog`. A watchdog that never
  trips while the p90 is high would mean the watchdog is not seeing the
  backlog, not that the backlog is absent.

## Deliberately still open

- **Seven-day completion and attestation.** v17 is a diagnostic
  `DATA_BLOCKED` session because its binary predates ADR-075/080. No current
  session is a candidate window. After the user's manual rebuild/restart from
  current source, one new session must complete with a terminal `SessionEnd`
  and prove one recognized continuity basis: exchange sequence, or the
  verified `public_hash_bbo_resync_v1` reconstruction with zero hash/BBO
  mismatches and successful REST repairs. The latter is the only public-feed
  fallback when the exchange emits `sequence: null`; it does not claim private
  queue/fill evidence. The session then needs a fresh independent denominator
  sweep, post-run Gamma resolution evidence, final coverage, arbitrary-leg
  receive-time replay, settlement-aware multi-leg portfolio replay, measured
  storage/retention evidence, and a clean binary-provenance check.
- **Shard capacity at the current weather universe.** The measured profile
  budget is `240 connections * 25 tokens = 6,000 concurrently subscribed
  legs`. The v17 checkpoint's 6,372 figure is historical append-only
  membership; a current public catalog probe observed 2,854 active markets /
  5,708 active legs. ADR-076/078 therefore distinguish `membership_tokens`
  from `peak_subscribed_tokens` and require exact-close retirement to keep the
  live population inside the measured budget. A post-ADR-081 session is still
  `DATA_BLOCKED` unless its recorded peak subscription evidence is feasible
  and a complete window passes every other gate. Duration alone cannot fix
  this.
- **Exchange-clock limitation.** `--clock exchange` is diagnostic only. In a
  receive-order journal an initial snapshot whose exchange timestamp predates
  the membership epoch's local observation time can be dropped in that view.
  Receive-clock replay remains the causal/default MM evidence path; do not
  label exchange-clock replay `pit_safe=true` under any circumstances; only
  receive-clock replay is PIT-safe.
- **Journal segments.** Coverage and replay can read explicitly ordered
  same-session files when only the final part carries `SessionEnd`, checking
  the sequence/hash chain across parts. `finalize_full_window.sh` and
  `simulate-portfolio` remain single-file paths. A restarted process starts a
  new session and cannot be concatenated into the same seven-day chain.
- **Strict cross-shard residual.** The historical 24h journal contains
  21,457 cross-shard delta contents that never appear on the owning stream;
  one active leg ends `repair_required`. The v5 strict audit therefore
  returns `DATA_BLOCKED`. The current collector does not spawn duplicate
  per-token shard subscriptions, so its own final scan is the relevant test;
  do not assume the historical residual away.
- **Historical 24h journal.** The killed journal has no terminal `SessionEnd`;
  its v4/v5 scans are point-in-time evidence, not completeness proofs.
- **Late-arriving closed-leg gaps.** Coverage intervals are receive-order based
  and closed at exchange time. A gap observed after a close but with an
  exchange timestamp inside the window cannot be back-applied; it is counted
  in `diagnostics.late_gaps_after_close` rather than silently passing.
- **Trade shortfall.** The v4 independent denominator is 52,243 versus 51,967
  observed in-window journal rows (0.9947169956, above the 0.95 gate). The
  shortfall must be re-measured on the full seven-day run.
- Private order lifecycle, exact own queue, cancel/replace confirmations,
  private fee receipts, and PnL remain `DATA_BLOCKED`, `PNL_PENDING`, and
  `NO-GO`.

## Cross-verification audit (2026-12-04)

Three independent reviews of the collector, plus a direct data audit, found
defects that made several readiness claims unsupportable. The conservative
badges (`DATA_INCOMPLETE` / `DATA_BLOCKED` / `PNL_PENDING` / `NO-GO`) were
always accurate; the "passing" and "complete" claims were not. Fixed in this
session:

- A failed lifecycle journal append was marked as emitted before the append
  succeeded, so a transient failure permanently suppressed the retry and the
  condition's legs accumulated uncovered active time forever.
- One conflicting duplicate condition failed the entire catalog page. Because
  the poll runs every ten seconds, the collector then stopped admitting every
  other newly listed market. The conflicting condition is now quarantined
  alone and reported.
- The seven-day launch decision lived in untested embedded shell Python and
  listed `pilot duration` as an exception reason, so a pilot that died after
  five hours could authorize a seven-day window. It now lives in tested Rust
  and refuses a short pilot. Verified against the live 22h snapshot:
  `BLOCKED_PILOT_GATE`, where the old logic returned
  `START_7D_WITH_PILOT_EXCEPTION`.
- Journal appends in gzip mode were acknowledged before they were durable, and
  a truncated journal read as a clean EOF. A journal now ends with a
  `SessionEnd` marker and reading one without it is an error.
  `--allow-unverified-journal` keeps pre-marker journals analyzable and labels
  every such report `journal_verified: false`.
- `replay_pass` only meant "no membership or book-apply error and at least one
  record", yet was documented as proof the whole journal replays. Committed
  evidence shows it `true` alongside 15,194 gaps. `replay_fidelity_pass` now
  requires every admitted leg to end the window with a usable book, and
  readiness gates on it.
- Trade and lifecycle coverage used denominators derived from the same
  journal, so both ratios were 1.0 by construction. Readiness now requires an
  independently attested denominator, and a bare `--expected-trades` count is
  refused.

Still open and material to any MM backtest claim:

- The old-binary 24h pilot journal has no `SessionEnd` marker and cannot be
  scanned without the explicit unverified flag, so its numbers are not
  completeness evidence.
- The pre-ADR-040 old-binary pilot snapshot reported 94.85% ready leg-time
  and a 41,655-second maximum gap at 22h. The corrected ADR-040/041 scan is
  the authoritative 24h evidence: 99.45% pooled ready time, 61-second maximum
  gap, zero unready legs at the end, and the two readiness reasons above.
  The historical coverage hole was real and was caused by the old non-rotating
  resolver; it is not evidence that the current collector is complete.
- Public L2 cannot supply private order IDs, exact own-queue position, or exact
  own fills. Any execution result remains a public-L2 proxy with
  `own_fill_exact=false`.
