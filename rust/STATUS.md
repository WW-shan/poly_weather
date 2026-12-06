# Implementation status

Status date: 2026-12-06.

## Current verdict (v13 running, 2026-12-06)

- **Audit outcome:** the audit that produced `CatalogPollEvent`, mixed-session
  rejection, fail-closed replay/tick handling, the corrected short-leg gate,
  same-price queue accounting, and the catalog observation-gap policy found
  that v2 cannot be attested as an MM window. Its binary predates the catalog
  poll journal and was built from a dirty worktree. v2 was stopped on
  2026-12-06 at about 15:43 CST after 3h36m and 3.87 GB compressed. Its journal has no `SessionEnd`; it is retained as historical
  point-in-time evidence only and must be scanned with
  `--allow-unverified-journal`. It is `DATA_INCOMPLETE` and never a completed
  seven-day window.
- **Delivery-latency defect (ADR-068):** an independent audit of the v3
  journal found websocket book deltas arriving with p90 44.5 s, p99 385 s and
  7.8% at least 60 s late. The backlog is per connection and grows until that
  connection is replaced; v3 never reconnected and drifted to 538 s, while a
  reconnect storm in v4 cleared every backlogged connection. The collector was
  idle throughout, single REST requests took 0.5-1 s, and an independent
  Python websocket probe through the same proxy saw the same latency, so the
  delay is in the proxy/upstream delivery path, not in the collector. A
  receive-time replay applies a frame when it arrives, so this was a material
  defect for MM replay.
- **Fix (commit `36af7aa`, ADR-068):** each websocket shard now carries a
  latency watchdog that drops a connection whose frames keep arriving at least
  10 s late for 60 s (at least 20 samples), journalling a `latency_watchdog`
  gap and reconnect. The coverage scan measures the delivery-latency
  distribution in constant memory, and readiness now requires p90 <= 5 s and
  a >=60 s share <= 0.1%. Under these gates v3 scans `DATA_BLOCKED` (74.25%
  within 5 s, 7.76% at least 60 s late); that is the correct verdict for it.
- **Per-connection throughput limit (ADR-069):** with the watchdog finally
  observing live traffic (v9), the p90 still exceeded the 5 s gate in most
  minutes. Sorting connections by frame rate showed a sharp limit: connections
  at or below about 85 frames/s (57 KB/s) had 0-5% late frames, connections
  above about 95 frames/s (63 KB/s) had 25-100%. The busiest shards were the
  backlogged ones, and reconnecting did not help because every generation of
  the same shard carried the same traffic. The fix is structural: 25 tokens
  per websocket connection instead of 100 (busiest shard near 40 frames/s),
  the watchdog tightened to 5 s / 30 s as a backstop, and a process-wide
  `/books` gate (8 in flight, 50 ms spacing) for the larger shard count.
  240 concurrent connections from this host were verified to connect and
  stream.
- **Activity-planned shards (ADR-070):** 25-token shards brought the median
  delivery latency down to 0.29 s but v10 still had nine connections above the
  per-connection limit, because traffic concentrates in a few markets: one
  market's two outcome legs produced 22,000-43,000 frames in a shard while its
  other 23 tokens were almost silent, so equal-count shards still packed two
  heavy markets together. The collector now counts book frames per token and
  every ten minutes re-plans any shard whose measured load exceeds 24,000 frames
  per window (about 40 frames/s), packing tokens largest-first into new shards
  and journalling a `ShardRebalance` record with the weights and the plan.
- **Startup pacing (v12 measurement):** v11's 15-minute scan showed a 93.4 s
  maximum startup latency against the 90 s gate. The `/books` gate was widened
  for the first 120 s (10 ms start spacing), but the binding constraint was
  the websocket connection ramp: first-snapshot time correlated 0.84 with
  shard id at 331 ms per shard, so the 4-way/100 ms ramp itself took about
  90 s for 240 shards. The ramp is now 16 concurrent connects with a 25 ms
  stagger.
- **v13:** running since 2026-12-06 21:08:08 CST in session
  `b33d9f72fd1240cda3417d620059abdf`, output `data/rust/full-v13`; expected end
  2026-12-13 21:08:08 CST. PID `18041`, tmux `polyweather-full-7d-v13`,
  monitor `polyweather-monitor-7d-v13`. The binary SHA-256 is
  `3d4cfebe2d538e57c1219a0bd675dacee5022676ccd20c6931f050e399efc68f`, built
  from clean commit `412a8752`, preserved under
  `data/rust/bin/412a8752-3d4cfebe/polyweather-collector`. At launch the live
  catalog admitted 5,884 legs; every leg had its first full-depth snapshot
  within 27.9 s (p50 14.8 s), inside the 90 s startup gate. v13 is the only
  candidate MM window; its 24-hour checkpoint and the final gates decide
  whether the activity-planned shards keep the latency distribution inside
  the gates for the whole window.
- **Superseded sessions:** v3 (`7d8afc63a6c24607b5bfb7e45d2f4d8c`, 43m46s,
  7.32 M records) ended with a clean `SessionEnd(reason=interrupted)` when the
  host was restarted; it scanned `journal_verified=true` but `DATA_BLOCKED`
  (two legs unready at the interrupted stop, and the delivery-latency gates).
  v4 (`61e6cfd491f140f7b56527af2f86f764`, 1h40m, 16.1 M records, binary
  `6254c97c...`) was stopped deliberately after the latency audit showed
  backlogged connections (p90 58 s, three connections at 54-261 s); it also
  has a clean interrupted `SessionEnd`; v5 (`73ca5c3748ce43ca811de81ed1475110`,
  18 min, binary `cad77315...`) was stopped for the binary-frame watchdog fix,
  and v6 (`7d69c994c34049089e3c1568c8cc55f9`, 12 min, binary `011d559b...`)
  for the string-timestamp fix, and v7 (`0e4659399f6d4c18aceace5af788b761`,
  10 min, binary `548cac46...`) for the object-frame fix, and v8
  (`ad4f51b8d22145678435faf1d0b2f35e`, 13 min, binary `d4288f34...`) for the
  initial-dump reconnect storm, and v9 (`6bd84c294b5c448e99ecbe841b6a4c01`,
  27 min, binary `1da3c224...`) for the per-connection throughput fix, v10
  (`c7ef5e10a27f4680a9e9eb4293cebd90`, 23 min, binary `a041930e...`) for the
  activity-planned shard fix, v11 (`867bc3ccba1142b087ca3cf891f01c3d`, 18 min,
  binary `ab6da216...`) for the startup pacing fix and v12
  (`d26f7e6090e14c3ba64096f2760ee942`, 4 min, binary `56c0eb71...`) for the
  connection ramp fix; all ended cleanly. All are historical `DATA_INCOMPLETE`
  evidence and never MM windows.
- **Readiness status:** `MM_BACKTEST_READY` is **not claimed**. v5 is
  collecting, not complete. Private lifecycle/queue/fees remain
  `DATA_BLOCKED`; PnL remains `PNL_PENDING`; production remains `NO-GO`.
- **Historical v2:** the earlier corrective v2 run is now superseded by
  ADR-066. Its smoke and 83-minute checkpoints remain evidence that the
  pipeline can scan and replay a live journal, not evidence of catalog
  completeness or MM readiness.
- **Operational note:** the live `last_error` channel can show a large
  `dropped_below_since_ms` count from a trade sweep. After ADR-067 these are
  rows before the session start, not in-window trade loss; the independent
  denominator sweep is the authority for in-window trade coverage. The status
  field remains bounded history and is not itself a readiness gate.

## Historical detailed verdict

- **24h pilot policy gate (v4):** `df16ff5b45364a08b6af073ca71beab4` scanned
  by v4 at `git_sha=47b2ec2` -> `DATA_COMPLETE`, `pilot_pass=true`,
  `mm_pass=false`. The only readiness reason is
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
- Streaming ordered journal reader and replay path. A single-leg replay does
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
- 288 Rust tests across core, transport, public API, post-run resolution,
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

Latest verification after ADR-060/061: `cargo fmt --check` PASS, `cargo clippy
--all-targets -- -D warnings` PASS, `cargo test --all-targets` **288 passed, 0
failed**. The running v2 binary was built before the ADR-060 documentation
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
  (SHA-256 `a4eb2601a38a458a26e982ff23f7cf0c428f9399e1b8b9501388a957e315d75f`):
  `START_7D`, `pilot_status=DATA_COMPLETE`, `allow_exception=false`,
  `pnl_status=PNL_PENDING`, `production=NO-GO`.
- The pre-ADR-040 scan, the ADR-040/041 intermediate scans, the old
  `2026-12-05_pilot_24h_attested_coverage.json`, and the old
  `2026-12-05_pilot_24h_launch_decision.json` are retained as history. Their
  `DATA_INCOMPLETE`/`BLOCKED_PILOT_GATE` verdicts and 0.8447 worst-leg figures
  are superseded and must not be cited as current.
- **Delivery-latency verification of v13.** The prediction (p90
  2.5-4.6 s, >=60 s share <= 0.003%) comes from replaying v3/v4 streams through
  the policy; only the v5 journal itself can confirm it. Review the
  distribution at the 24-hour checkpoint and at the end of the window, and
  read `gap_reason_counts.latency_watchdog` alongside it: a watchdog that
  never trips while the p90 is high would mean the watchdog is not seeing the
  backlog, not that the backlog is absent.

## Deliberately still open

- **Seven-day completion and attestation.** v2-v12 were stopped as historical
  `DATA_INCOMPLETE`; v13 is the only candidate window and is running.
  It must finish with a terminal `SessionEnd`, then generate its own
  `denominator-sweep` export and attested file, coverage report, arbitrary-leg
  replay, and multi-leg portfolio evidence. Until then the full window is
  unverified and `MM_BACKTEST_READY` is not claimed.
- **Strict cross-shard residual.** The historical 24h journal contains
  21,457 cross-shard delta contents that never appear on the owning stream;
  one active leg ends `repair_required`. The v5 strict audit therefore
  returns `DATA_BLOCKED`. The running 7-day collector does not spawn duplicate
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
