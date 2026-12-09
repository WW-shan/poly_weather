# Requirements traceability

Status date: 2026-12-09. This is an implementation and evidence map, not an
MM-readiness claim. The authoritative readiness verdict is produced by the Rust
coverage evaluator against a completed window.

| Requirement | Implementation | Verification / evidence | Current status |
|---|---|---|---|
| Generic category/tag profiles; weather is not core | `profile::ProfileSpec`, `profiles/weather.toml`, catalog pagination | profile and generic-outcome tests including a synthetic compute profile; no weather branch in book/WAL/replay/coverage/execution | implemented |
| Every active condition and every outcome leg | profile `include_active=true`, catalog admission, per-leg membership | canary: 4,518 legs; 24h pilot: 7,378 admitted legs, 8 membership epochs | implemented |
| Append-only point-in-time membership | `MembershipJournal`, membership epoch journal records | membership monotonicity and future-membership tests | implemented |
| Full aggregated L2 depth | `BookCache` snapshot/delta levels, depth retained | full-depth, snapshot, delta, touch, sequence/generation tests | implemented |
| Gaps, reconnect, sequence, REST repair | journal `Gap`/`Reconnect`/`RestRepair`; collector repair loop | gap/reconnect/repair tests; live diagnostics | implemented |
| Continuity for MM replay | `SequenceContinuity` supports exchange sequence or verified `public_hash_bbo_resync_v1` (reconstructed orderbook-summary SHA-1, BBO match, non-empty applied REST anchor, periodic applied repair, tick-change verification); `ReadinessPolicy` and execution fail closed | coverage/readiness/finalizer/execution tests including unsequenced, hash-presence-only, mismatch, missing-context, empty-repair, pending-tick, and gap cases | implemented; current public CLOB feed sends `sequence: null`, so the verified hash/BBO basis is required; 2026-12-09 v18, shard50, and liquid-subset canaries all failed strict hash/BBO continuity |
| Exchange and local receive timestamps | `JournalRecord.exchange_ts_ms` and `received_at_ms`; receive-clock PIT is the default, exchange-clock is diagnostic only | journal/replay tests; exchange-clock non-PIT limitation documented | implemented |
| Public trades | condition-scoped Data API sweeps; WebSocket trade signal retained separately | trade sweep, dedup, coverage, execution tests; live pilot sweeps | implemented |
| Lifecycle and exact settlement | rotating Gamma resolver; exact `closedTime` + current `resolutionStatus` / legacy UMA 0/1 | public API, resolver, settlement, and coverage tests; ADR-058 live-schema test | implemented |
| Tick size, minimum size, public fee schedule | catalog enrichment; metadata-change records; fee curve | profile, metadata, execution-fee, and readiness tests | implemented; missing values remain unknown |
| Arbitrary-leg replay | `replay --token`, streaming token filter over one journal file, receive-clock PIT | replay tests; historical arbitrary-leg probe | implemented; exchange-clock is diagnostic only; multi-file final evidence unsupported |
| Multi-leg inventory, latency, cancel, partial fills, fees, settlement | `ExecutionSimulator` and streaming portfolio replay; scheduled cancel/replace; `settlement_events`, `settled_positions`, `portfolio_complete` | execution/core tests including timed cancel/replace without a trade, exact settlement, lifecycle-close handling, closed/non-accepting market rejection, and a dual-clock arrival gate | implemented; public-only queue proxy, `own_fill_exact=false`, PnL pending |
| Portfolio action evidence | report fields `partial_fill_orders`, `cancelled_orders`, `replaced_orders`, `order_latencies_ms`, `fee_schedule_orders`; finalizer requires non-zero positive-latency exercise | core action-evidence test; finalizer action-evidence test; zero-latency refusal test | implemented; a full-window portfolio must still be produced on real data |
| Explicit queue model | `public_l2_touch_conservative_v1`; every fill `own_fill_exact=false` | queue-consumption, marketable-order rejection, and fill tests | implemented |
| Storage measurement and retention | compressed WAL, fast storage metrics, `FULL_WINDOW.md` retention rule | storage tests; live pilot measurements | implemented; final window pending |
| Readiness standard | `FULL_WINDOW.md`, `ReadinessPolicy`, evaluator statuses, catalog observation-gap policy, delivery-latency, continuity and shard-capacity gates | readiness unit tests; coverage reports | implemented; historical v4 pilot output was `DATA_COMPLETE` on an unverified journal; v2-v18 historical; ADR-090 stopped the full-universe route after v18, shard50, and liquid-subset canaries remained `DATA_BLOCKED`; no candidate MM window exists |
| Collector health counters | append-error and parse-error sibling evidence are required by readiness; missing or non-zero values are `DATA_BLOCKED` | readiness tests for missing, non-zero, and zero append/parse errors | implemented |
| Delivery latency | per-shard latency watchdog on text and binary frames; `DeliveryLatency` distribution in coverage; p90 and >=60 s readiness gates | watchdog unit and binary-frame integration tests; latency distribution test; readiness gate tests; v15 11h49m coverage | implemented; v15 passes both 5 s / 60 s gates; v17 old-binary diagnostic, new run pending |
| Websocket shard capacity | `ProfileSpec::shard_capacity_for_population`, hard `max_websocket_shards` planner bound, exact-close subscription retirement, status/manifest `shard_capacity`, coverage readiness gate | capacity boundary, status-evidence, retirement, and readiness tests; v17 historical membership 6,372 vs current catalog 5,708, with peak subscription the readiness high-water | implemented; v18 stayed below nominal token capacity but was activity-infeasible; the 1000-volume liquid subset passed capacity but failed continuity; ADR-090 stopped further shard tuning |
| Catalog poll journal and all-active admission | `CatalogPollEvent`, `scan_journal` catalog facts, `max_catalog_gap_seconds`; complete poll is journaled only after membership admission succeeds | catalog completeness, failed-membership-admission, failed-poll, empty-page, quarantine, and active-paused admission tests | implemented; v2 predates it, so v2 is `DATA_INCOMPLETE` |
| Fail-closed replay and session binding | `JournalReader` session check, replay/execution error propagation, post-run resolution health, unverified downgrade | mixed-session, invalid snapshot/delta/tick, post-run missing/invalid, and unverified-journal tests | implemented |
| Independent denominators | `denominator-sweep`, typed `IndependentDenominators`, window-scoped trade re-sweep, hash-bound attested file | denominator/unit and mock-pagination tests; 24h attestation evidence; session/window mismatch tests | implemented; bare counts cannot reach the library as independent |
| Post-run boundary resolutions | `resolution-sweep`, separate `postrun=true` evidence, exact source-journal SHA-256/byte binding, session-bound coverage merge | postrun unit tests, binding tests, and public smoke evidence | implemented; never backdated into replay; unbound historical evidence cannot authorize a new final attestation |
| Immutable evidence binding | one-read profile digest and parse, APFS scan clone, post-scan SHA-256, scanner binary/git/profile/session/schema/readiness binding | CLI and script tests, including same-size mutation and unverified-state labeling | implemented; source-verified only until a completed-window finalizer run exists |
| Rust migration state | `MIGRATION_ANALYZE.json`, `MAP.md`, `DESIGN.md` | rust-anything map; Python collector kept as differential oracle | new-app path accepted; whole-app port rejected |

## Readiness milestones

- Post-audit state (2026-12-06): v2 was stopped because its pre-audit binary
  lacks catalog-poll journaling and cannot prove catalog completeness; it is
  historical `DATA_INCOMPLETE`. A clean-build seven-day run is required.
  The catalog observation standard is at least one complete poll and a maximum
  gap of 120 seconds between complete polls (with 30-second polling in the
  weather profile). A transient failure inside that bound is tolerated; a
  persistent quarantine or an empty page is not.
- 24h pilot (`df16ff5b45364a08b6af073ca71beab4`): v4 release at
  `git_sha=47b2ec2` produced the historical `DATA_COMPLETE` /
  `pilot_pass=true` launch decision, with the only reason
  `full duration 86475003ms is below 7d`. The journal has no `SessionEnd`;
  current-source unverified downgrade would report `DATA_INCOMPLETE`, so this
  is not current pilot or MM evidence. `mm_pass=false`,
  `pnl_status=PNL_PENDING`, `production=NO-GO`.
- 7d full window: v2 session `127b81dec8e94ca3b5a36cf7a0f49083` was stopped
  at 3h36m and is historical `DATA_INCOMPLETE` because its binary predates
  `CatalogPollEvent`. The first attempt
  `6932bf6122014a95992324a1f452120d` was interrupted at 11h51m by the ADR-059
  all-or-nothing `/books` repair defect, v3/v4 were stopped around the
  delivery-latency audit (ADR-068), and v5 ran the first watchdog build that
  missed binary frames, v6 was blind to string timestamps, v7 to the object
  frame shape, v8 counted the initial book dump, and v9 used 100-token shards
  over the per-connection limit, v10 still packed heavy markets together, and
  v11/v12 exposed the startup ramp, v13/v14 exposed whole-interval average
  churn, v15 validated the peak-activity design over 11h49m but hit an
  external Gamma catalog outage, and v16 exposed the batch `/books` omission
  fixed by ADR-072. The v17 run from clean commit `ed0864e9`
  cannot qualify: its binary predates ADR-075's hard connection budget and
  live evidence already shows 429 handshakes and hundreds of unready legs.
  The live v17 checkpoint contains 6,372 historical membership tokens, while
  a current public catalog probe observes 5,708 active legs. ADR-078 separates
  append-only membership from the live subscription set and requires
  exact-close retirement to keep the current population inside the measured
  `240 * 25 = 6,000` budget. A new window from post-ADR-081 source must first
  be manually rebuilt, restarted, and
  completed with a feasible capacity plan; until it closes with `SessionEnd`,
  a fresh denominator-sweep, final coverage, arbitrary-leg replay, and
  portfolio evidence, `MM_BACKTEST_READY` is not claimed.
- Post-v4 fixes (ADR-049..059): cross-shard content merge/snapshot handoff,
  typed denominators, replay admission/deferred ordering, final-mismatch
  fidelity, catalog admission failure isolation, live-snapshot labeling,
  resync omission preservation, overlap-safe self-audit denominators,
  verified-finalizer defaults, current Gamma resolution schema, and partial
  `/books` repair. The v5 strict rescan of the historical 24h journal is
  complete and reports `DATA_BLOCKED`; it is not a v2 completeness claim.

## Current evidence

- v17 is running in session `fd40d4262b7f4400bec577a7f28f11af` (output
  `data/rust/full-v17`, start 2026-12-07 11:22:03 CST). Its live health is
  `DATA_BLOCKED`: the old planner has repeatedly hit HTTP 429 handshakes and
  left 774 tokens unready at the 8h checkpoint. The 8h checkpoint file
  `2026-12-07_v17_8h_live_health_checkpoint.json` has SHA-256
  `75a18897865c15b9e7b983bf0124fcd0aae643de0741ad95d9e041c364dcd6d4`;
  the 4h30 snapshot file has SHA-256
  `3515c03e1c6eb17e75ab197fdb4c743a3ad7352f7a5cacdfea1a26703feb0312`.
  They are diagnostic evidence, not a candidate completed window. The
  clean-build binary SHA-256 is
  `2b3a885bf5a38750dc4786dea0ba0feafc59d8922d9259c0f9c49a981814ce41`
  from commit `ed0864e9`. It carries the ADR-068 latency watchdog on both
  websocket frame arms, the ADR-071 peak-activity planner and latency-split
  drain, and the delivery-latency readiness gates. This is a running
  collection, not a readiness verdict. The current source additionally has
  the ADR-073/074/075 fail-closed fixes below; those are not in the running
  binary until a manual restart/build.
- **Current source readiness hardening (not in the running v17 binary):**
  catalog keyset truncation/repeated-page protocol failures are never masked;
  the measured websocket connection budget is hard, including new-listing
  merges; membership epochs are session/schema/sequence/observation-time
  validated and atomic; coverage and replay share lifecycle time rules;
  persisted gap sequence evidence survives replay; late in-window gaps trim
  ready credit; tick/minimum metadata and exact settlement provenance are
  validated; execution requires membership admission and exposes resting
  orders; negative delivery latency blocks readiness; evidence/manifest
  directory fsync failures propagate. These are source-level guarantees with
  429 passing tests, not live v17 proof.
- v15 (session `677480bdb5f34edaaa64a09740d03fbf`, 11h49m, clean
  interrupted `SessionEnd`) is the strongest interim scan: 5,884 admitted and
  metadata-complete legs, `leg_ready_fraction=0.9989549`,
  `minimum_leg_ready_fraction=0.9984677`, 27.282 s maximum startup latency,
  39 s maximum unresolved gap, 0.1862% touch mismatch, replay and
  replay-fidelity pass, 99.8084% of deltas within 5 s and 0.000703% at least
  60 s late. It is `DATA_INCOMPLETE` because of duration, missing independent
  denominators, and a 24m32s external Gamma catalog outage.
- Superseded sessions: v3 `7d8afc63...` (43m46s, interrupted by a host
  restart; scans `DATA_BLOCKED` under the delivery-latency gates with 74.25%
  of deltas within 5 s and 7.76% at least 60 s late), v4 `61e6cfd4...`
  (1h40m, stopped after the latency audit), v5 `73ca5c37...` (18 min, first
  watchdog build observed only text frames), v6 `7d69c994...` (12 min, second
  build read only numeric timestamps), v7 `0e465939...` (10 min, third build
  read only array frames), v8 `ad4f51b8...` (13 min, initial-dump reconnect
  storm), v9 `6bd84c29...` (27 min, shards over the per-connection limit), v10
  `c7ef5e10...` (23 min, heavy markets packed together), v11 `867bc3cc...`
  (18 min, startup pacing), v12 `d26f7e60...` (4 min, connection ramp), v13
  `b33d9f72...` and v14 `e468f416...` (whole-interval activity churn), and v15
  `677480bdb5f34edaaa64a09740d03fbf` (11h49m, external Gamma outage). All have
  clean interrupted `SessionEnd` records and are historical
  `DATA_INCOMPLETE`.
- The historical 24-hour pilot `df16ff5b45364a08b6af073ca71beab4` remains
  readable only with `--allow-unverified-journal` because it has no
  `SessionEnd` (`journal_verified=false`). Its scan is point-in-time evidence,
  not a completeness proof.
- Authoritative v4 pilot evidence:
  `data/research/rust_collector/2026-12-05_pilot_24h_attested_v4_coverage.json`
  (SHA-256 `67e9f5a3dc6abbf819457634d6fac1de2eea77959d7b3c2b133b1c6ffb0e6200`).
  It reports 7,378 admitted/metadata-complete legs, 51,967 in-window public
  trades against an independent 52,243 denominator (`0.9947169956`), 887/887
  independent lifecycle closes, 61-second maximum gap, zero unready legs at
  the end, `minimum_leg_ready_fraction=0.9989574188`, and replay fidelity true.
  Its only readiness reason is 24h < 7d; consequently `status=DATA_COMPLETE`,
  `pilot_pass=true`, `mm_pass=false`.
- Typed launch evidence:
  `data/research/rust_collector/2026-12-05_pilot_24h_v4_launch_decision.json`
  is `START_7D` with `pnl_status=PNL_PENDING` and `production=NO-GO`.
- Independent denominator file:
  `data/research/rust_collector/2026-12-05_pilot_24h_attested_denominators.json`
  (52,243 trades; 887 closes; session and window bound).
- The 6h44 stable-clone diagnostics remain historical evidence and are not a
  pass for the 24-hour or full window. The old `DATA_INCOMPLETE`, 0.8447 and
  `BLOCKED_PILOT_GATE` documents are retained only as history; do not cite
  them as the current verdict.
- Strict cross-shard audit (`2026-12-06_pilot_24h_strict_cross_shard_coverage.json`,
  SHA-256 `4d49a21d2d5d2e36e457a20326053343742682e398f61135e7d06cfc6a575ee3`)
  re-scans the same historical 24h journal with the ADR-049 reorder buffer and
  reports `DATA_BLOCKED`: 21,457 cross-shard delta contents never appear on the
  owning stream, leaving one active leg `repair_required`. This is the old
  binary's dual-subscription residual; it does not retcon the v4 launch
  decision, but the historical journal is not claimed replay-complete.
- The first two live point-in-time full-window scans
  (`2026-12-06_full_7d_2h24_snapshot.json` and
  `2026-12-06_full_7d_2h45_snapshot.json`) are `IN_PROGRESS_NOT_COMPLETE`.
  The 2h45 scan reports 5,840 admitted/metadata-complete legs, 229 observed
  condition closes, `never_ready_legs=0`, four active `repair_required` legs at
  the instant, `leg_ready_fraction=0.9980721822`, zero gap events, and zero
  unresolved gap seconds. Its self-audit trade ratio is 1.0 by construction
  after ADR-056; it is not an independent coverage claim.
- At 11h51m the in-progress independent denominator re-sweep reported 22,378
  expected public trades / 22,256 observed (`0.9945482170`) and 561/561
  lifecycle closes. This validates the denominator path above threshold but
  remains an in-progress window, not the final 7-day verdict.
- The ADR-058 rebuilt post-run resolution sweep covers 2,920/2,920 admitted
  conditions and finds 561/561 in-window closed conditions with exact
  `closedTime` + one-1/rest-0 settlement (572/572 including post-window
  closes). The event-time snapshot still reports `settled_legs=0` because it
  did not load postrun evidence; the final scan must apply it.
- `2026-12-06_full_7d_catalog_reconciliation.json` shows the live active
  catalog (2,691 conditions / 5,382 legs) is fully present in append-only
  membership; the 229 membership conditions / 458 legs absent from the active
  catalog are the lifecycle-closed history. This is universe coverage, not a
  completed-window verdict.
- The v2 startup check at 2026-12-06 12:09 CST reported `append_errors=0`,
  `parse_errors=0`, 250,206 events, 4,652 ready / 4,652 registered tokens,
  ~20 MB gzip, and 279 GiB free. This is a startup health check, not a
  readiness verdict. Binary/source provenance is hash-bound in
  `data/research/rust_collector/2026-12-06_full_7d_v2_launch_provenance.json`
  (SHA-256 `c959022b0c48dd10c10f6b255f0f9b0588aa1abcbefef3eb41e7e4afab2fff04`);
  the 32-minute smoke coverage plus arbitrary-leg replay is in
  `data/research/rust_collector/2026-12-06_full_7d_v2_smoke_evidence.json`
  (SHA-256 `389d4b692ce40dd0d811625f653b5b2a15ee971eee4ec0af3d3c4611d619e9fd`).
  Both remain point-in-time, not readiness claims.
- The full-window contract is `rust/FULL_WINDOW.md`; it applies to the next
  completed post-ADR-081 seven-day run, not to a pre-bound `vN`. The
  corrective v2 session `127b81dec8e94ca3b5a36cf7a0f49083` (output
  `data/rust/full-v2`) and the interrupted first session
  `6932bf6122014a95992324a1f452120d` are historical pipeline evidence only.
  `MM_BACKTEST_READY` remains reserved for a completed seven-day journal from
  the current source that passes every gate, including a recognized continuity
  basis (`exchange_sequence` or verified `public_hash_bbo_resync_v1`) and
  feasible peak-subscription capacity. The current public feed's
  `sequence: null` requires the verified hash/BBO fallback; it does not permit
  an exact-sequence or private-queue claim.

## Blocked boundaries

- Private order lifecycle, exact own queue position, private fills, private
  fee receipts, and private resolution timing: `DATA_BLOCKED`.
- PnL: `PNL_PENDING`.
- Production: `NO-GO`.

No public-L2 replay may claim exact own fills, private queue position, or
strategy profitability.
