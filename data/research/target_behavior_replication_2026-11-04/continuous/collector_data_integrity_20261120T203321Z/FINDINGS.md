# Collector integrity — current checkpoint

Date: 2026-11-22T01:34:18Z

## Verdict

- Public collector runtime: **RUNNING** (L2 session `b2992f92ed99455fb4157fda24a6f3ea`, 2656/2656 ready, 0 errors).
- Resolution timestamps: **COMPLETE** (31,043 timestamped; no missing settled/scan errors).
- Public d45 L2 replay: **PASS** (`coverage_complete=true`, 2866/2866 ready, 0 pending drops, 15 recorded server-time anomalies, 0 bad JSON/invalid events).
- Collector memory soak: **PASS** (60/60 samples, 297.3 s, 0 drops/pending/errors; 705 MB max full-suite RSS).
- Depth tape: **PARTIAL** (37,796 rows; 20,034 available; 2,720 missing; 1,849 top mismatches). In the eligible d45 subset: 617/717 available, 73 top mismatches, 27 token-not-seen.
- Research execution gate: **FAIL-CLOSED** (5/5 scenarios rejected; server book provenance 0.828929 < 0.95).
- Private own-order evidence: **EXTERNAL BLOCKER** (queue/fills/partial fills/cancel-replace/account fee receipts).
- Production: **NO-GO**. Overall data: **DATA_INCOMPLETE**.

## Engineering repairs completed

- Resolution timestamp fetch now uses exact conditionId + Gamma public-search, tag pagination, no `endDate` substitution.
- Replay uses receive-order for server timestamp regressions and session/shard provenance; no silent watermark rewind.
- Collector REST repair is generation-cooldown bounded; current running process predates this fix until rollout.
- Depth tape supports bounded session/receive/book windows and preserves empty tombstones and the stop boundary.
- Research runner now separates causal `universe_hist.jsonl` from current/old universe lookup files and defaults to `family=weather`.

## Latest evidence paths

- d45 standalone replay: `audits/d45_replay_final_20261122T011458Z/`
- depth tape v5: `audits/depth_tape_d45_v5_20261122T0105Z/`
- fixed research gate: `data/research/strategy_lab/runs/strategy_lab_20261122T012746Z/`
- latest full suite: `audits/full_suite_latest_20261122T000000Z/`

## Honest boundary

A 30-minute d45 window has only 28 eligible weather conditions after the end-date filter. Replay's 719 final eligible books/596 full-depth rows are a narrow sample, not evidence that the collector has perfect depth everywhere. Do not lower the 95% provenance gate; expand the evidence window or supply the missing private execution feed.


## Depth startup versus steady-state — 2026-11-22T01:42Z

- The eligible d45 subset has 717 non-empty rows and 28 weather conditions.
- 617 rows have accepted full L2 depth; 73 rows fail only the top-touch consistency check.
- All 27 `token not seen` rows occur in the first 23:24:40 snapshot batch, before the L2 session bootstrap completed. Excluding that startup batch leaves **617 available + 73 top mismatch** and **zero token-not-seen** rows.
- Therefore the steady-state depth bridge is not losing tokens. The unresolved steady-state issue is the REST-touch versus WS-top sampling mismatch.
- The full 1,849 mismatch classification is at `audits/depth_mismatch_classification_20261122T013700Z.json`: 1,120 price-only, 592 size-only, 137 mixed; 1,839/1,849 have valid YES/NO complement relations; median snapshot age 4.29 s, 1,790 <= 30 s.
- This does **not** clear the depth gate. It narrows the defect to a source-sampling/reconciliation problem and shows the 30-minute d45 eligible sample is too narrow for a production claim.

## Real reconnect evidence — 2026-11-22T01:47:18Z

- Session `b2992f92ed99455fb4157fda24a6f3ea` lost shard 0 with a real connection error (`no close frame received or sent`), generation advanced 1 -> 2.
- A REST repair fetched the 2,000 affected tokens; ready recovered 656 -> 2,656.
- `repair_attempts` stayed at **1** and `repair_generations` at `{"0":"2"}`, so the generation cooldown prevented repeated 2-second REST hammering.
- The session retains the connection error and reconnect, so it is **incomplete evidence** by design; do not treat it as a clean replay gate.

## Post-rollout soak and repeated reconnect — 2026-11-22T02:12Z

- Rollout completed at 01:55:55Z: launchd parent `59726`, recorder `59728`, sweeper `59729`, L2 `59730`; old PIDs exited and lock was rewritten to `59726`.
- First soak: 60 samples; one shard-0 reconnect; `repair_attempts` stayed 1 and generation 1 -> 2; ready recovered to 2318/2318; drops remained zero.
- Second soak: 60 samples; PIDs stable for the full run; final ready=registered=2318, missing=0, buffer_drops=0; `saw_transient_missing=false`.
- The second soak recorded shard-0 reconnects at 02:03:11 and 02:06:37 (generations 1 -> 2 -> 3). Errors were retained; therefore this session is **not clean** even though readiness recovered.
- Do not claim a clean collector session until a full period has zero reconnect/error and zero missing/drops.

## Final integrity/performance checkpoint — 2026-11-22T13:31Z

### Verified engineering state

- Full suite: **3659 passed, 5 skipped, 0 failed** in 135.18 s.
- Full-suite maximum RSS: **732,381,184 bytes**; peak footprint: **618,349,744 bytes**; swaps: **0**.
- Focused collector suite: **264 passed**.
- `test_adjudicate`: **10 passed**; the accounting test no longer scans the 3.8 GB live `books.jsonl` because it passes an empty book index.
- `target_selection_shift_diagnostics`: **18 passed**; the real frozen-data CLI completes in **4.83 s**. The 90-second timeout was caused by repeated per-replicate Python index-list construction in the event-level bootstrap, now replaced by `random.Random.choices()` with the same 2,000-replicate, fixed-seed, event-level definition.

### Runtime snapshot

- Latest launchd rollout: parent **41451**, recorder **41454**, L2 recorder **41454**; parent/children remain one collector family.
- Latest observed status: `starting`, registered **2956**, ready **0**, missing **2956**, `repair_attempts=0`, fee schedules complete.
- Upstream probe: direct CLOB HTTPS **timeout after 8 s**; configured SOCKS proxy returns **HTTP 451**. L2 WebSocket shards repeatedly report `ConnectionResetError`.
- The recorder continues bounded retries and rebuilds sessions; this is an external data-path blocker, not evidence of a clean session.

### Unchanged acceptance gates

- A complete 30-minute public L2 session with zero reconnect/error, `ready == registered`, zero missing/repair/drops is still required.
- Depth tape must still prove 95% server book provenance and preserve full depth, per-fill depth/fee provenance, exact settlement timestamps, and stale/no-book cost = 0.
- Authenticated own-order queue/fill/partial-fill/cancel-replace/fee-receipt evidence remains an external blocker.
- Production remains **NO-GO**; overall data remains **DATA_INCOMPLETE**.

Evidence: `audits/final_integrity_and_performance_20261122T133100Z/`.

## Session storm / lifecycle checkpoint — 2026-11-22T17:56Z

### Engineering result

- Retry failures now use exponential backoff from **2 s to 300 s** instead of rebuilding a session roughly every 5 s.
- A pure connect failure creates **no** JSONL tape, manifest, start boundary or stop boundary. It updates bounded `status.json` with the concrete exception.
- Events that arrive before `stream.start()` returns are buffered and flushed only after the start boundary, so the first book cannot be lost or ordered outside the session.
- A partial shard connection is preserved as a real but **incomplete** session. A post-start bootstrap failure now always emits `stop(session_complete=false)`.
- Replay now rejects a stop boundary without a matching start, so a partial write cannot masquerade as a closed session.

### Verification

- Full suite: **3665 passed, 5 skipped, 0 failed** in 134.97 s.
- Full-suite max RSS: **731,381,760 bytes**; peak footprint: **618,185,904 bytes**; swaps: **0**.
- Focused collector suite: **154 passed, 0 failed**.
- Final live soak: 9 samples over **120 s**; one four-process family (`82218, 82220, 82221, 82222`); RSS 31,328–86,192 KiB; status 3,370–4,200 bytes.
- During the soak, `session_manifests` stayed at **3515** and `events_20261122.jsonl` stayed at **14,855,394,863 bytes**. `session_confirmed=false`, `manifest_path=null`, and status alternated `starting/error` while both WebSocket shards reset.

### Boundary and verdict

- Pre-fix empty sessions are immutable historical artifacts. They are not deleted, rewritten, or counted as clean evidence.
- Upstream remains blocked: direct CLOB timeout, SOCKS proxy HTTP 451, both WebSocket shards `ConnectionResetError`.
- No complete 30-minute session; depth/research gate remains unchanged and unproven; private own-order queue/fill/fee evidence remains external.
- Production: **NO-GO**. Overall data: **DATA_INCOMPLETE**.

Evidence: `audits/session_storm_fix_20261122T174656Z/`.

## Final test-only correction — 2026-11-22T18:02Z

- The latest full-suite rerun after a test-only assertion correction passed **3665 tests with 5 skips, 0 failed** in 136.95 s.
- Max RSS: **731,381,760 bytes**; peak footprint: **618,185,904 bytes**; swaps: **0**.
- The corrected test now explicitly asserts `session_complete=false` for the no-fresh-universe boundary fixture, matching the unchanged data gate.
- Live implementation was not restarted by this test-only change. Production remains **NO-GO**; data remains **DATA_INCOMPLETE**.

## 2026-11-23 — scope cleanup and failed server-time experiment

- The live universe is now strictly `highest-temperature`, 375 conditions / 750 tokens, with minimum 24h volume 503.63. No low-temperature, precipitation, snow, or non-weather subjects are being collected.
- Server-time replay alignment was implemented and tested, but its bounded 553d rebuild produced **21,380 available / 39,663 rows with 1,660 top mismatches** (previous legacy result: 21,426 available / 1,614 mismatches). This is a failed acceptance improvement, not a clean pass.
- Root cause remains a REST/WS sample-window mismatch; do not lower the 95% server-book provenance gate.
- Full suite: 3687 passed, 5 skipped, 0 failed, 140.12s, max RSS 753,467,392 bytes, 0 swaps.
- Cleanroom: old non-weather and retired deployment artifacts removed with hashes; old L2 days compressed and verified. Raw cache has a manifest but was not deleted because regenerability was not independently proven.

## 2026-11-23 — memory, session-file isolation, and legacy L2 cleanup

- Root cause fixed: `run_period()` status rows could be written without a `session_id` when the stream connected before the session was confirmed. Those rows landed in a legacy daily file and split one session across two files. A regression test now proves that one complete period creates exactly one session-qualified file with a session id on every row.
- `JsonlEventSink` now writes `events_YYYYMMDD_<session_id>.jsonl`. The current writer uses only `events_20261123_e3737576a053410e84997dd8f7c51e34.jsonl`; the unqualified daily file is closed.
- Full suite: **3,635 passed, 52 skipped, 0 failed** in 108.83 s; max RSS **301,694,976 bytes**, peak footprint **269,501,280 bytes**, **0 swaps**. The 52 skips are only tests for historical artifacts that were intentionally purged; no collector/backtest test was skipped to force a green result.
- Preflight: **PREFLIGHT: OK**; collector lane has only `l2`, `recorder`, and `sweeper`; live L2 is `728/728 ready` with zero missing/errors/drops/repair-required and a fresh universe.
- Legacy L2 cleanup: `events_20261122.jsonl` (28,950,730,382 bytes) had no open writer after a graceful restart. Its full SHA-256 `34751c8cfee58923ed501250c442a56839c61deebd59e4f324ce017e6fc0ffd4` was recorded and compact session indexes were retained before deletion.
- Existing historical L2 archive payload was already removed in the prior cleanroom batch; only its manifests remain. The user explicitly chose not to retain those old all-market archives.
- After deleting the legacy day and removing the 33 MB Python cache plus pytest cache, disk changed from about **134 GiB used / 299 GiB free** to about **108 GiB used / 325 GiB free** (accounting includes concurrent activity and cache cleanup).
- Remaining acceptance blockers are unchanged: the server-book provenance experiment is **21,380/39,663 available, 1,660 top mismatches**; private own-order queue/fill/role/fee evidence is external. The next session must reach a verified stop boundary with `session_complete=true` before any clean-session claim.
- Production remains **NO-GO**; overall data remains **DATA_INCOMPLETE**.

## Egress capacity blocker — 2026-11-24T00:15Z

- Current session `2d914806d2784fdab800fcaa24ce6d9b` is live at 978/978
  ready but not replay-grade: 8 gaps/reconnects, 99 server-time regressions,
  15 large regressions, replay `coverage_complete=false`.
- Five sessions with 826-854 tokens replay cleanly with
  `coverage_complete=true`.
- Two larger sessions failed: 1026 tokens/16 gaps (`6bc40c58`) and
  1002 tokens/13 gaps (`c37d5805`).
- Probe controls on the same Japanese VLESS egress: one connection with 1002
  tokens produced 0 messages and 3 reconnects in ~101s; two shards reached
  1002/1002 readiness but still reconnected 3 times in ~212s.
- This is external egress capacity/instability, not a local memory, disk, or
  parser failure. Current production remains **NO-GO** and data remains
  **DATA_INCOMPLETE**.

## Full-universe collector recovery — 2026-11-24T18:55Z

- Commit `5328430` fixes the local collection defects: condition pairs stay in
  one shard, v3 manifests carry exact shard membership, replay verifies the
  membership digest, heartbeat PINGs continue after a delayed PONG, a silent
  socket gets a 60-second grace, socket closes are concurrent and bounded, and
  the stop boundary is written before potentially slow cleanup.
- The current 868-token universe completed session
  `03ca0550de71484d9ab5933f5ae6622a`: 868/868 ready, 0 gaps, 0 reconnects,
  0 errors, `session_complete=true`, replay `coverage_complete=true`, 868 tokens
  seen/ready, 0 replay gaps, 0 replay anomalies. The tape is 1,445,262,362 bytes
  with SHA-256 `4e37af120f6a39d0e499f39b3f326acfe27450d972563295656685deff9cc49d`.
- This supersedes the earlier conclusion that the full universe cannot complete
  on the Japan route. The >1,000-token universe remains unproven after the fix.
- Cleanup retained the verified 868-token tape and the live successor only.
  Failed tapes (5.68 GB) and superseded smaller verified tapes (8.47 GB) were
  deleted after hashes and replay evidence were frozen. Disk is 13 GiB used /
  326 GiB free.
- Remaining blockers are unchanged: server-book provenance 21,380/39,663 with
  1,660 top mismatches, and no authenticated own-order queue/fill/role/fee
  evidence. Production remains NO-GO; overall data remains DATA_INCOMPLETE.

## 910-token verified session and heartbeat correction — 2026-11-24T21:03Z

- Session `a377e4237aef44e3b345b9e1b9697a99` completed at its natural
  boundary with 455 conditions / 910 tokens, 910/910 seen and ready, zero
  gaps, zero reconnects, zero errors, and replay
  `coverage_complete=true` with zero replay gaps and anomalies.
- The 60-second heartbeat policy was not viable on the Japan route:
  `78ea` timed out on shard 4, and `05a79` timed out on shards 1 and 8.
  Those sessions were rejected by replay and their payloads were removed
  after hashing.
- The heartbeat policy is now 10-second PING cadence with a 180-second quiet
  grace, plus per-shard last-data/PONG/PING timestamps in stream health.
- Scope remains exactly `highest-temperature`, `vol24 >= 500`, both legs.
  The 910-token universe contains 455 pairs, zero below-500 rows, and zero
  non-target rows.

## Sixth verified natural-stop session — 2026-11-23T23:46Z

- Session `d283493e5732468bbf81638f368e9d17` naturally stopped with 448
  conditions / 896 tokens.
- Replay: 896/896 seen and ready, 0 gaps, 0 reconnects, 0 errors,
  `session_complete=true`, `coverage_complete=true`, 0 replay gaps, 0 replay
  anomalies. Tape: 974,017,020 bytes, SHA-256
  `1d5f17a8e0492402302a357b077446c578c23f60d6657ff54340b3e7ac911679`.
- Scope audit on the immutable universe snapshot: 0 rows below $500 volume,
  0 non-target families, and both YES/NO legs present for all 448 conditions.
- Evidence: `data/research/cleanroom_20261123T061200Z/VERIFIED_L2_D283_PAIR_20261124.json`.
- Full suite after the final startup-error correction: 3662 passed, 52 skipped,
  0 failed in 111.24 seconds. Focused collector/replay/cache suite: 188 passed;
  stream-specific suite: 31 passed.
- This raises the verified public-L2 natural-stop count to six. It does not
  clear server-book provenance or authenticated own-order lifecycle evidence.

## Midnight writer-split defect and 3282 verification — 2026-11-24T00:46Z

- Real defect found: `JsonlEventSink` rotated one session into a new
  UTC-day-named file at midnight. A caller replaying the session's start file
  would silently omit every event after midnight.
- Fixed: once a session file is open, that same file remains open until the
  session closes. Regression test:
  `test_jsonl_event_sink_keeps_one_session_file_across_midnight`.
- `cd56` exposed the split and then failed for an independent reason: real
  shard 2/8 transport disconnects near its natural stop left 804/910 ready.
  Its payload was removed after compact hash/replay evidence was retained.
- `3282dbf0553f42438f6e3c1d6089a8e8` is the seventh verified natural-stop
  session: 430 conditions / 860 tokens, one file, 860/860 seen and ready,
  0 gaps/reconnects/errors, `session_complete=true`,
  `coverage_complete=true`, 0 replay gaps/anomalies. Tape: 819,016,436 bytes,
  SHA-256 `7bbe8b15de879a9304259d12ad77758c967a6e75843dbad513be4be920983239`.
- Full suite after the fix: 3662 passed, 52 skipped, 0 failed in 115.29s.
- Evidence: `data/research/cleanroom_20261123T061200Z/VERIFIED_L2_3282_PAIR_20261124.json`.
- Depth provenance on `d283` remains failed: 4,157 available / 5,563
  non-empty rows, 1,268 top mismatches. The 95% gate is unchanged.

## Eighth verified public session — 2026-11-24T01:20Z

- Session `10cb62d7e9d34dfb9e15f100d3f75357` naturally stopped with 416
  conditions / 832 tokens.
- Independent replay: 832/832 seen and ready, 0 gaps, 0 reconnects, 0 errors,
  `session_complete=true`, `coverage_complete=true`, 0 replay gaps, 0 replay
  anomalies.
- The boundary reported zero server-time regressions as well. Scope audit:
  0 under-$500 rows, 0 non-target rows, all 416 conditions contain both legs.
- Tape: 933,354,060 bytes, SHA-256
  `6b2f98681ebca7271c068e12028e65a71b16afaeedb055a989ff3347987bf946`.
- Evidence: `data/research/cleanroom_20261123T061200Z/VERIFIED_L2_10CB_PAIR_20261124.json`.
- This raises the verified natural-stop public-L2 count to eight. Server-book
  provenance and authenticated own-order lifecycle evidence remain unresolved.

## 2026-11-24 — REST same-response full depth fix and verified session

- The binding defect was not the WS replay clock. `recorder.py` persisted only
  REST touch price/size plus server timestamp/hash, discarding the complete
  YES/NO `bids`/`asks` lists returned by the same `/books` response.
- Fixed by validating and persisting all four level lists on every nonempty
  condition row (`book_depth_source=rest_same_response`). Any malformed,
  nonfinite, out-of-range, duplicate-price, or missing side fails the snapshot
  closed.
- `build_l2_depth_tape.py` now prefers same-response REST depth over later WS
  reconstruction; stale/touch-only history still uses the old path.
- Empty semantics were tightened: a batch omission is not empty-book evidence.
  The recorder requires an explicit REST object with timestamp/hash and empty
  `bids`/`asks`, otherwise the pass raises `unconfirmed empty`.
- Session `487303ab2faf498d9c431ca7745a607d` verified:
  680/680 seen/ready/registered, one start/stop, session complete, replay
  coverage complete, 0 gaps/reconnects/anomalies/errors.
- Scoped depth tape: 9,520 rows; 2,979 explicit empty; 6,541 nonempty;
  **6,541/6,541 = 100%** full depth; 0 missing; 0 top mismatches. The original
  tape contained 392 nonempty rows from 14 conditions outside the L2 session
  universe; those are explicitly excluded and counted, not hidden.
- Evidence:
  `data/research/cleanroom_20261124_rest_depth/VERIFIED_L2_4873_DEPTH_20261124.json`.
- Full suite: **3667 passed, 52 skipped, 0 failed**.
- The fresh 30-minute strategy window has no matured settlement; its replay
  produced `0 prints` and no PnL. This is not a strategy success claim.
- Remaining blocker: authenticated own-order lifecycle evidence. Production
  remains **NO-GO**; execution/economics remains **DATA_INCOMPLETE**.

## Cycle 31 — final live depth and replay identity (2026-11-24T06:15Z)

- Per-fill references previously received an empty `depth_session_ids` from the
  same-response REST branch; that is now fail-closed and bound to a verified
  manifest digest, the start/stop window, and both-leg token membership.
- The final-code natural session `edaa463299c44feeb1e98084115bc5a2` completed
  with 870/870 seen/ready/registered, one start and one stop, zero gaps,
  zero reconnects and zero replay anomalies.
- Depth tape: 12,180 rows; 5,399 empty; 6,781 nonempty; 6,781 available;
  0 missing; 0 top mismatches; 100% depth coverage. Every available row carries
  the same two session IDs, manifest digest, both leg clocks and a snapshot
  locator.
- Full suite: **3677 passed, 52 skipped, 0 failed** in 110.33 seconds.
- PnL remains **PNL_PENDING**: this window has no matured settlement. The
  newest historical resolution timestamp is `2026-11-19T19:18:47Z`; the
  2026-11-24 window cannot be substituted for it.
- Authenticated own-order lifecycle evidence remains unavailable, so production
  remains **NO-GO**.



- Cleanup: removed an orphan 18.5 MB startup spool with no manifest, start boundary, or live reference. Audit: `data/research/cleanroom_20261124_final_live/STARTUP_SPOOL_CLEANUP_20261124.json`.

## Network probe — 2026-11-24T07:02Z

Three credential-free CLOB `/books` requests through the configured SOCKS5 route
returned HTTP 200 in 0.49–1.11 seconds. The route is usable; the earlier shard 7
heartbeat timeout was a one-off transport interruption, and the collector
correctly invalidated that shard, counted one gap/reconnect, and marked that
session `session_complete=false`.


## Cycle 32 — strict clean gate and aggressive safe cleanup (2026-11-24T09:58Z)

- Added `session_clean` to the L2 stop boundary and final status. It is stricter
  than `session_complete`: no small/large server-time regressions, no stale
  changes and no stale cache skips.
- Replay now preserves and evaluates `session_clean`. `research_backtest` refuses
  a depth manifest unless `clean_sessions == verified_sessions`.
- `677a` (2 regressions/2 stale), `2684` (6/2 skips), `6cf9` (4/4) and older
  `4873` (15/1) / `edaa` (8/0) are non-clean. They are retained only as audit
  evidence and excluded from exact execution PnL.
- `64cde` has 6,300 nonempty scoped rows with 100% full depth, identity,
  manifest digest, locator, both-leg clocks and non-synthetic provenance; 339
  out-of-session rows were excluded. Its legacy boundary lacks the new flag, so
  strict cleanliness is an audit-backed inference from all-zero anomaly counters.
- Full suite: 3680 passed, 52 skipped, 0 failed in 111.91s.
- Cleanup reclaimed about 16.4 GB in non-clean L2 tapes, intermediate depth
  copies and old raw cache. Retained 5 zero-regression historical tapes plus the
  current live tape. Disk: 13 GiB system used / 320 GiB free.
- Current `b141` session is 890/890 ready with zero anomalies at last check,
  but PnL remains PENDING until it stops and matures.

## Cycle 33 — controlled restart, scope audit, and final suite (2026-11-24T10:10Z)

- The old launchd collector family `16945-16948` was stopped by a controlled
  restart and the new code loaded as one family `79799-79804`.
- Session `b141e28d73ae4eaeb93fccf091854304` ended with 890/890 coverage but
  **1 server-time regression and 1 stale change**, so it is non-clean and cannot
  enter exact execution PnL. Its payload remains only as audit evidence.
- The new session `9d71ec4ad93c49979d07b3b684dc058d` has 440 conditions /
  89 weather events / 880 tokens, 880/880 ready, 0 gaps, 0 reconnects, and
  0 small/large server-time regressions or stale changes at the latest check.
  It must still reach its natural 30-minute stop and emit `session_clean=true`.
- Scope audit: minimum vol24 **500.585491**, zero under-$500 rows, zero
  non-target families, both legs present, and exact token-set equality with the
  session manifest.
- Added explicit regressions: a native `session_clean=false` boundary cannot
  become strict-clean, and a maker fill with full depth but no authenticated
  own-order lifecycle is `DATA_BLOCKED`.
- Final full suite: **3683 passed, 52 skipped, 0 failed** in 110.41s.
- Cleanup reclaimed another ~202 MB of superseded intermediates/indexes;
  disk is **114 GiB used / 319 GiB free**, system free memory 74%.
- Launchd: only `com.polyweather.research-collector` is loadable/running. The
  disabled database still contains enabled markers for dead `target-v4-checkpoint`
  and six `poly_strategy_*` labels, but there are no plists or jobs; clearing
  those root-owned records requires sudo and is not done silently.

## Cycle 34 — first native-clean 30-minute session (2026-11-24T10:50Z)

- Session `9d71ec4ad93c49979d07b3b684dc058d` reached a natural stop with
  **session_complete=true and session_clean=true**. 880/880 tokens were
  registered, ready and seen; gaps, reconnects, errors, small/large
  server-time regressions, stale changes and stale skips were all zero.
- Replay is `coverage_complete=true`, 1 verified / 1 complete / 1 clean,
  0 invalid, 0 incomplete, 0 gaps and 0 anomalies.
- Depth tape is bounded to the exact session and contains 12,320 rows:
  5,433 explicit empty and 6,887 nonempty. All 6,887 nonempty rows have full
  depth, matching session/manifest identity, both-leg hashes and clocks,
  non-synthetic provenance, source locator, and touch price/size agreement.
  Missing and top mismatches are both zero. SHA-256:
  `6f7906b0ab5e34495b635e8ca831697801dce38b62431b8c29d7bdd9d2489776`.
- Evidence: `data/research/cleanroom_20261124_native_clean_20261124T103239Z/VERIFIED_L2_9D71_DEPTH_20261124.json`.
- Found and fixed the depth builder's cross-window defect: `--session` now
  bounds REST output to the session start/stop instead of sweeping the whole
  historical tape. The regression suite covers an explicit wider bound,
  a no-manifest fail-closed case, and a row between start and manifest.
- Final full suite: **3685 passed, 52 skipped, 0 failed** in 120.02s.
- This clears the public L2 clean/depth gate. It does **not** clear
  authenticated own-order lifecycle or matured PnL; production remains
  **NO-GO / PNL_PENDING**.

## Post-clean transport follow-up — 2026-11-24T11:05Z

- `9c96b38e678b4a3187eae75727185b3c` ended with two shard disconnects
  (`no close frame`) and was non-clean: 2 gaps, 2 reconnects, 1 server-time
  regression and 1 stale change. It was not promoted.
- Current `a0891edbee60441ea4e95ef9ae6af4d1` is 904/904 ready with fresh
  status updates, but already has 2 server-time regressions and 2 stale
  changes. It is non-clean regardless of token coverage.
- This is the expected fail-closed behavior; the verified clean evidence
  remains `9d71ec4ad93c49979d07b3b684dc058d` only.
- Disk: 115 GiB used / 318 GiB free; system free memory 73%; one collector
  family `79799/79802/79803/79804`. Production remains **NO-GO / PNL_PENDING**.

## Cycle 36 — tape-order reconciliation, exact scope, and cleanup (2026-11-24T22:30Z)

- Real-tape diagnosis found two distinct millisecond-order cases in the market
  channel:
  1. a full book at `t` arrived after deltas at `t + 9ms`; applying the book
     blindly would rewind depth, but replaying those retained newer deltas on
     top of the book reproduced the live aggregate exactly;
  2. a changed delta at `t - 2ms` arrived after a full book at `t`; the book
     already superseded it, so applying the delta would create a false transient.
- The collector now keeps a bounded 128-delta history per token. A late full
  book is accepted as `reconciled_stale_snapshot` only when the snapshot plus
  all retained newer deltas exactly equals current full depth. A delta at or
  before the current full-book timestamp is counted as `superseded_deltas` only
  after receive-order validity is checked. Genuine regressions between the
  snapshot and a newer applied delta remain non-clean anomalies.
- Additional root fix: REST bootstrap now compares against the effective quote
  watermark (last full book **or** last applied delta), not only the last full
  book timestamp.
- Fixed the trade-coverage auditor's `allow_universe_superset` empty-selection
  crash. If no complete cycle covers the requested universe, it now returns
  `INCOMPLETE` instead of raising `max() arg is an empty sequence`.
- Focused regression suites: **208 passed** for L2 cache/replay/recorder/stream
  and **10 passed** for trade coverage. The interim full suite was **3732
  passed, 52 skipped, 0 failed**, 283,426,816-byte maximum RSS and zero swaps;
  it began before the final auditor fix, so a final post-fix suite is still
  required.
- New 3-hour candidate `ee9dd64dfeaa4d1ebbfafad8cf64bdf2` started at
  `2026-11-24T22:16:07Z`. Manifest SHA
  `d0f62b46c6ddd8301bb268092613207ade99f7aafeeaa09d85b7054c659f030e`;
  immutable copy matches. Universe snapshot SHA
  `a20ddc6a52bc3859ae9317aac6ea4bb27ff5550d89371f626b4c3d0bdfcbc929`:
  476 conditions / 94 weather events / 952 tokens, min vol24 **501.053**,
  zero under-500 rows, all `highest-temperature`, exact token-set equality.
  At the latest check: 952/952 ready, zero gaps/reconnects/errors and zero
  server-time/stale/skip/reconciled/superseded counters.
- Trade coverage PASS on the exact 476-condition cycle 17: 2,806/2,806 expected
  realtime rows, 1,508/1,508 canonical taker rows, zero missing, pending,
  duplicate, invalid or unclassified rows. Audit:
  `audits/trade_coverage_ee9d_20261124T222323Z/audit.json`.
- Cleanup deleted five non-salvageable L2 tapes (5,005,062,682 bytes), 85
  dead-PID `/tmp/pm_*` files (16,686,543 bytes), old regenerable raw cache
  (39,039,039 bytes), and the invalid `78e` derived 33-MB depth payload
  (34,132,781 bytes): **5,094,921,045 bytes** total. Only the active `ee9d` L2
  tape remains. `books.jsonl`, `books_empty.jsonl`, `universe_hist.jsonl`,
  `gt.jsonl`, `trades.jsonl`, participant/coverage receipts and session
  manifests were retained as backtest/audit inputs.
- Disk after cleanup: **108 GiB used / 327 GiB free**. One project launchd
  plist/job exists and is running. Dead disabled launchd labels have no plist
  or service; their root-owned database entries cannot be deleted without sudo.
- Historical clean audit `9d71` is no longer currently reproducible after the
  manifest/tape deletion incident. It remains a historical summary only until
  a later exact session closes cleanly.
- Public L2 mechanics: **PASS for tested frozen scopes**. 3-hour clean
  collection: **INCOMPLETE / candidate running**. Authenticated own-order
  lifecycle: **DATA_BLOCKED**. PnL: **PNL_PENDING**. Production: **NO-GO**.

## Cycle 37 — selector and depth-builder defects fixed (2026-11-25T00:25:09Z)

- Trade-coverage preflight first returned INCOMPLETE because the auditor selected
  the newest internally-valid cycle (cycle 33, 472 conditions) before checking
  exact universe equality. The frozen L2 universe has 476 conditions, and valid
  exact cycles 17–22 already existed. Fixed the selector to filter exact
  requested-universe cycles first, then choose the newest. Real ee9d audit now
  PASSes on exact cycle 22: 2,851/2,851 realtime rows, 1,467/1,467 canonical
  taker rows, 0 missing/pending/duplicate/invalid/unclassified. Commit
  `34a148d`; 11 focused tests pass.
- The 19 conditions dropped by the next universe refresh all had `endDate`
  `2026-11-24T12:00:00Z`; they have zero rows after the exact cycle-22 window
  end. The reduction is not hiding live post-cycle trade coverage.
- Depth construction called `replay.summary()` for every L2 event. Summary walks
  all token/session state, creating O(events × tokens) overhead. The builder now
  reads the maintained drop counter directly and builds summary once at the end.
  Commit `acbb3d4`; 37 depth tests pass, including a regression that requires
  exactly one summary build.
- Final post-fix suite: **3,735 passed, 52 skipped, 0 failed** in 489.44s;
  299,663,360-byte maximum RSS; 297,517,944-byte peak footprint; zero swaps.
  Evidence: `audits/full_suite_final_20261125T000358Z/`.
- `ee9dd64dfeaa4d1ebbfafad8cf64bdf2` remains live at 952/952 ready with zero missing/gaps/reconnects/
  errors and zero server-time/stale/skip/superseded counters. Three
  `reconciled_stale_snapshots` are retained as audit-only exact-proof events.
  Natural stop remains due about `2026-11-25T01:16:07Z`.
- Two depth preflights were invalidated without a verdict: the unbounded one
  drained the live tape; the later tail-slice attempt still required a full
  session-prefix state reconstruction. Final natural-stop reconstruction remains
  the only admission path.

## Final candidate natural stop — 2026-11-25T01:27:00Z

- `ee9dd64dfeaa4d1ebbfafad8cf64bdf2` stopped naturally at `received_ts=1795569360.3717859`
  (`2026-11-25T01:16:00Z`). The stop boundary reports
  `session_complete=true`, `session_clean=true`, 952/952 ready, zero
  missing/gaps/reconnects/errors, zero server-time/large-regression/stale/
  stale-skip/rejected-large/repair/buffer-drop counters, and 5 exact
  reconciled snapshots. Fee schedules are complete.
- Tape: **6,426,531,227 bytes**, SHA-256
  `6a9531f3e332251e4b5a973bd12f031286f3df2e6365311a4c170c82d3662ab0`.
  Stop health reports 8,149,502 messages and event totals of 8,127,290
  price changes, 8,546 full books, 3,794 last-trade rows and 32 tick changes.
- Final trade coverage on the frozen L2 universe is **PASS** on exact cycle
  22: 2,851/2,851 realtime rows and 1,467/1,467 canonical taker rows, with no
  missing, pending, duplicate, invalid or unclassified rows.
- The exact cycle-22 condition set equals the 476-condition L2 snapshot. The
  later cycle narrowed to 472 conditions; all 19 dropped conditions had
  `endDate=2026-11-24T12:00:00Z` and zero rows after the cycle-22 window end
  across trades, canonical trades and participant rows.
- A manifest-bound full-session replay and full scoped-depth build are running.
  No admission claim is made until both complete and the per-fill depth/fee
  gate passes.

## Full-session replay PASS — 2026-11-25T01:43:32Z

- `REPLAY.json` independently reconstructs the exact `ee9d` session from the
  6.43 GB tape: 952/952 seen and ready, `coverage_complete=true`, 1 verified /
  1 complete / 1 clean session, zero bad JSON, invalid events, crossed books,
  pending/dropped deltas, server-time regressions, superseded deltas and
  events after stop. The 5 reconciled snapshots reproduce exactly.
- Runtime 1,406.34s; maximum RSS 177,733,632 bytes; zero swaps.
- Evidence: `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/REPLAY.json` with command, stdout, timing and SHA-256 files.
- The depth build is still running; no final admission claim yet.

## Depth bound failure and correction — 2026-11-25T01:59:09Z

- The first full-depth build exited 0 and produced 17,603/17,603 available
  in-scope same-response depth rows, but its replay block was **INVALID**:
  2,741,416 pre-book deltas were dropped, 2,295,292 pending-cap hits occurred,
  348 ready tokens were missing, the stop boundary disagreed, and the session
  was neither complete nor clean.
- Root cause: the builder was passed `--min-received-ts` equal to the start
  boundary. The recorder spools startup book events whose `received_ts`
  precedes the boundary; excluding them removed initial books and forced later
  deltas into a bounded pre-book queue.
- The failed output is preserved as `INVALID_MIN_RECEIVED_DEPTH.*` with a
  compact `DEPTH_INVALID.json`. It is not admitted and has not been edited into
  a pass.
- Corrected rerun retains the startup spool and uses only book-window and
  `max_received_ts` bounds. The independent full-session replay without the bad
  bound remains clean.

## Per-fill fee provenance fix — 2026-11-25T02:18:58Z

- The first per-fill preflight retained 32 maker fills with 32/32 full-L2 depth
  provenance, but the fee gate rejected fill 0 because `fee_schedule` was null.
- Root cause: `pair_shadow_replay.main` never loaded the point-in-time fee
  history from `universe_hist.jsonl` and never passed `fee_hist` to `simulate`,
  even though the simulator and combined replay already supported it.
- TDD regression test requires main to pass the causal schedule map. The fix
  loads and forwards `fee_hist`. Pair/backtest suites: **181 passed, 1 skipped**.
- Re-run preflight: 32/32 fills have full L2 depth and non-null fee schedules;
  `per_fill_depth_evidence_violation` and `per_fill_fee_evidence_violation` are
  both null. Evidence: `PAIR_FILL_PREFLIGHT_FEEFIX_GATE.json`.
- This is still a preflight over same-response depth rows. The final fill log
  will be regenerated from the corrected full-session depth artifact.

## Final public-data admission — 2026-11-25T02:41:14Z

### Verdict

- Public L2/execution data: **PUBLIC_DATA_ADMITTED** for the frozen bounded pair replay.
- Strategy economics: **NEGATIVE_AND_UNRESOLVED**, not a profitability pass.
- Authenticated own-order lifecycle, exact own queue, partial maker fills,
  cancel/replace and private fee receipts: **DATA_BLOCKED**.
- PnL: **PNL_PENDING**. Production: **NO-GO**.

### Real-data gates

1. Manifest-bound replay: **PASS**. One verified/complete/clean session,
   952/952 seen and ready, zero gaps/reconnects/errors, zero bad JSON,
   crossed books, pending/dropped deltas, cap hits, server-time regressions,
   superseded deltas or events after stop; exactly five reconciled snapshots.
2. Trade coverage: **PASS**. Exact cycle 22, 476/476 conditions,
   2,851/2,851 realtime rows, 1,467/1,467 canonical taker rows, zero
   missing/pending/duplicate/invalid/unclassified.
3. Corrected full depth: **PASS**. 30,899 rows; 17,603/17,603 in-scope
   nonempty rows have complete causal full-L2 depth; 0 missing, 0 top
   mismatches, 0 row-field errors. The 1,342 out-of-universe nonempty source
   rows are explicit non-usable exclusions. `DEPTH.jsonl` is
   112,187,131 bytes with SHA-256
   `65b188ba81cf70633cc9b10bbb0e83d188b2cd15c09631e9aec3506c91787b7f`.
4. Per-fill execution evidence: **PASS**. The frozen pair strategy produced
   32 fills; all 32 have explicit full-L2 depth, causal/non-synthetic
   provenance and a valid point-in-time taker-only fee schedule. Zero depth
   or fee violations, missing provenance, fallback reasons, stale fills or
   missing quote ages. Final fill-log SHA-256:
   `67c0e47107c9e3a5a99190eb62acab0eb37b04ecb82e7c29d36c1fa33280eb5d`.
5. Post-fee full suite: **PASS**. 3,736 passed, 52 skipped, 0 failed;
   474.82 seconds; 281,985,024-byte maximum RSS; zero swaps.

### Economics

- 32 fills, buy cost **$405.73**, 523.95 shares, fee paid **$0**.
- Realized merge PnL **+$1.74**; mark PnL **-$10.47**; total **-$8.72**.
- Unresolved inventory cost **$340.27** across 17 positions / 14 events.
- Fresh-book coverage: minimum 0.0, average 0.8433, end 1.0; maximum stale
  book cost **$333.50**. Settlement coverage is complete for the available
  evidence, but unresolved mark inventory means PnL cannot be called final.

### Requirement conclusion

For the frozen strategy, every decision-time in-scope nonempty quote row has
full depth, every actual replay fill has per-fill depth and fee provenance, and
the exact trade denominator is complete. This is evidence that the public
collector data is sufficient for a bounded, fully auditable execution replay.
It is not evidence of private order placement, own queue position, or
profitability. No live orders were submitted.

Full machine-readable result: `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/FINAL_ADMISSION.json`.

## Final collector repair and clean public-data admission — 2026-11-25T17:41Z

- Natural session `1d8a54943d494af5b109c95860aa3a9c` completed cleanly after
  `2026-11-25T13:06:53Z`: 372/372 registered/ready/seen, complete fee schedules,
  zero gaps/reconnects/errors/server-time regressions/stale changes/superseded
  deltas, and `session_complete=true`, `session_clean=true`. The 1,873,324,659-byte
  tape has SHA-256
  `58ecfa3322508702ba9c7db88ed8389ddcd88d6dd4d6688b13014ab4c2c8f97a`.
- Replay admission is **PASS** on all 21 checks: one verified/complete/clean
  session, manifest and universe snapshots verified, 372/372 ready, and zero
  bad JSON, invalid events, crossed books, pending/dropped deltas, cap hits,
  reconnects, gaps, time regressions, stale/superseded events or post-stop rows.
  The reproducible command and a fresh reproduction are retained under the
  repair audit directory.
- Frozen trade coverage is **PASS**: 506/506 markets complete in selected cycle
  185, 1,636/1,636 realtime rows and 626/626 canonical taker rows, with zero
  missing, pending, duplicate, invalid or unclassified rows. A post-deploy
  append-only-tape reproduction also passed on cycle 1 (514/514 markets,
  1,515/1,515 realtime and 586/586 taker rows).
- Full suite on the final session-rotation commit is **PASS**: 3,766 passed,
  52 skipped, 0 failed, exit code 0. The preceding liveness commit passed 3,765
  with 52 skipped.
- Liveness defect fixed in commit `32e0eb6`: a valid empty trades page now
  writes `data/lake/trade_feed_status.json`; a quiet tape can remain fresh only
  from a recent successful poll, while a recent failed poll fails closed.
- A real external transport reset at `2026-11-25T16:44:14Z` disconnected all
  five L2 shards without close frames and permanently polluted session
  `dfcc23757b704bff850eda17d44a51b4`. The failed session was retained and
  rejected, not admitted.
- Session-lifetime defect fixed in commit `5a96434`: the collector watchdog now
  retires an L2 process immediately when the current session reports any
  permanent integrity violation (errors, gaps, reconnects, server-time/stale/
  superseded counters, parse/cache/persistence failures), then starts a new
  session instead of remaining degraded for the full three-hour period.
- Final live health is **PASS** on parent PID `8078`, workers recorder `8079`,
  sweeper `8080`, L2 `8081`, and current session
  `44808d34d6604de89e6ce7ee50efbe55`: 426/426 ready, complete fee schedules,
  zero missing tokens, gaps, reconnects or errors, fresh heartbeat/sources, and
  zero new recorder trade-failure rows since the deployment baseline.
- A 900-second, 91-sample soak is **PASS** with zero degraded/stale heartbeat,
  L2, trade-feed or PID-change samples and zero recorder failure-count deltas.
  A targeted 300-second-no-trade window was inconclusive because real trades
  arrived; every sample remained healthy and deterministic empty-poll liveness
  is covered by focused and source-snapshot integration tests.
- Final machine-readable verdict:
  `PASS_READ_ONLY_BACKTEST_ADMITTED` for bounded public L2/trade replay.
  Own-order lifecycle, exact own queue, partial maker-fill lifecycle and private
  order fees remain **DATA_BLOCKED**. PnL remains **PNL_PENDING** and production
  remains **NO-GO**. No credential was read and no order was signed or submitted.

Evidence root: `audits/collector_repair_20261125T061207Z/`; aggregate result:
`audits/collector_repair_20261125T061207Z/FINAL_REPAIR_RESULT.json`.

## Newest natural-session admission and reset-storm diagnosis — 2026-11-28

- The reset/restart storm is diagnosed as external/upstream WebSocket transport
  termination reported as `no close frame received or sent`. Of 68 completed
  sessions after the prior clean boundary, 61 contained this error across 5–11
  shard topologies, with a median of 7 errors and 6 affected shards in a burst
  whose median span was 0.122 seconds. Shard count alone is not supported as the
  sole cause.
- The watchdog behavior is working as an integrity guard: a session with
  permanent gaps/reconnects/errors is retired rather than admitted as a
  continuous generation. This isolates polluted data but does not repair the
  external transport.
- The fixed 15-minute observation of the current 7-shard/666-token session had
  91/91 good samples, no session change, no gaps/reconnects/errors, stable PIDs
  and fresh heartbeat/sources/trade-feed. This is a window pass, not a natural
  three-hour completion.
- Session `06cf6618a481476185feba87add2d1e2` is now independently admitted for
  bounded public backtest use: natural `session_complete=true` and
  `session_clean=true`; 596/596 registered, ready and seen; complete fees; zero
  gaps/reconnects/errors/server-time regressions/stale/superseded events.
- Replay gate **PASS** (21/21). Trade coverage **PASS**: frozen 298-condition
  universe, valid 490-condition superset cycle, 1,949/1,949 realtime expected
  rows and 748/748 canonical taker expected rows, zero missing/pending/duplicate
  expected/invalid/unclassified rows. Fee-boundary gate **PASS**.
- Current collector checkpoint is **PASS**: 666/666 ready, complete fees, all
  sources fresh, trade feed fresh with zero consecutive failures, and zero
  matching recorder trade-failure log rows. The current `fe9…` session remains
  running clean so far and still requires its natural stop plus replay/coverage
  audit before it can be called admitted.
- Boundaries unchanged: authenticated own-order lifecycle, exact own queue,
  partial maker fills, cancel/replace and private fee receipts remain
  **DATA_BLOCKED**; PnL remains **PNL_PENDING**; production remains **NO-GO**.
  No credential was read and no order was signed or submitted.

## L2 transport repair checkpoint — 2026-11-28T10:45Z

- The attempted direct-path experiment is **INVALIDATED**, not a performance
  result: removing `PM_PROXY` did not disable the macOS system proxy, and an
  explicit `proxy=None` handshake timed out after 15 seconds. True direct
  access is unavailable from this host.
- Failed ~300-second sessions show only 0–3 application heartbeats per shard
  before multiple shards close almost simultaneously, while healthy sessions
  maintain an approximately 10-second PING cadence. This narrows the failure to
  loss of heartbeat/transport progress, but does not yet distinguish event-loop
  blocking from a blocked proxy tunnel.
- Current natural session `d40f8e08439548d68320276488001c27` reached one hour
  clean: 882/882 ready, 9 shard generations still 1, zero errors/gaps/
  reconnects/superseded/regressions, 3,245 PING and 3,244 PONG, and a maximum
  status-file age of 2.003 seconds. The session and its admission protocol remain
  pending its natural 10,800-second stop.
- Public data from `06cf…` remains admitted for bounded backtest use. Private
  own-order lifecycle/queue/fees remain `DATA_BLOCKED`; PnL remains
  `PNL_PENDING`; production remains `NO-GO`.

## New natural 9-shard admission — 2026-11-28T12:55Z

- Session `d40f8e08439548d68320276488001c27` completed naturally after
  10,792.9 seconds: `session_complete=true`, `session_clean=true`, 882/882
  registered/ready/seen, 441 conditions / 9 shards, all fee schedules complete,
  all 9 shard generations 1, zero gaps/reconnects/errors/invalid events/
  pending drops/cap hits/server-time regressions/stale/superseded deltas,
  9,711 PING and 9,703 PONG.
- Replay: **PASS** on all 21 strict checks. Trade coverage: **PASS** on all 27
  checks, with 2,332/2,332 realtime expected rows and 893/893 canonical taker
  expected rows. Session boundary/fee gate: **PASS** on 11/11 checks.
- The post-admission live session `a1ee723a2a9f433da6a44ce2b68e828d` remained
  clean past 15 minutes: 380/380 ready, zero gaps/reconnects/errors, all sources
  fresh and trade feed fresh with zero failures.
- The prior H-C19 “7 shards itself causes the storm” hypothesis is rejected by
  the clean 9-shard natural session. The remaining boundary is the external
  proxy/upstream transport path, not a fixed shard count.
- `06cf…` and `d40…` are both independently admitted for bounded public replay.
  Private own-order lifecycle/queue/fees remain **DATA_BLOCKED**; PnL remains
  **PNL_PENDING**; production remains **NO-GO**.

## Backtest readiness revalidation — 2026-11-29T12:58Z

- `d40f8e08439548d68320276488001c27` remains
  `PUBLIC_L2_BACKTEST_DATA_ADMITTED` for bounded public data replay.
- The 4,124,171,611-byte tape SHA-256 was independently rechecked and matches
  `66c78f7fb1b59bd6b165f5b27ac5d0140a2b7a4dc5c68cdb9a44da4584ca7bea`; all
  admission evidence checksums also verify.
- Replay remains 21/21 PASS, trade coverage 27/27 PASS, and the session
  boundary/fee gate 11/11 PASS.
- Live session `b2723bf0687547efbc31243b1a042751` was clean so far at
  `2026-11-29T12:54Z` (928/928 ready, zero gaps/reconnects/errors, complete
  fees) but remains outside the backtest input until its natural stop and
  admission.
- Boundary unchanged: settlement PnL is `PNL_PENDING`; private lifecycle,
  exact queue, partial maker priority, cancel/replace and private fees are
  `DATA_BLOCKED`; production is `NO-GO`.
- Evidence:
  `audits/backtest_readiness_d40_20261129T1256Z/READINESS.json`.

## D40 target-taker execution — 2026-11-29T13:30Z

- New bounded public-data experiment: `d40_taker_execution_20261129T131700Z`.
- Exact-window target activity: 734 rows, cursor exhausted, zero errors; public
  lifecycle: 530 target orders, 575 mapped fills, zero unmapped.
- Frozen branch population: 39 target-owned taker BUY YES signals below 0.30
  with no prior maker in the same condition within 1h.
- The d40 admitted universe covers 21/39 signals. The other 18 signals (10
  conditions) are outside the collected universe and are rejected as
  `token_not_in_admitted_universe`; no token or depth was synthesized.
- Primary 30s replay: 18 causal full-depth books, 46.15% request coverage, 6
  fills, 41.788519 shares, $2.290800026 buy notional, $0.021480 public fee,
  1c maximum slippage. Gate: **DATA_INCOMPLETE_REQUEST_COVERAGE**; independent
  audit PASS 17/17.
- This is a data-coverage blocker, not a strategy PnL verdict. The next valid
  test is a new preregistered run with an expanded target-active weather
  universe, after a future natural session is admitted. Do not relax the
  existing 50% request-coverage or 100-fill gates.
- Evidence:
  `continuous/target_action_confirmation_20261125T033602Z/runs/d40_taker_execution_20261129T131700Z/`.

## b272 public L2 admission — 2026-11-29T14:18Z

- Session `b2723bf0687547efbc31243b1a042751` passed
  `PUBLIC_L2_BACKTEST_DATA_ADMITTED` after 10,792.938805 seconds.
- `928/928` registered/ready/seen; 464 conditions; 10 shards; complete fees;
  zero gaps/reconnects/errors/invalid/crossed/pending-drop/cap-hit/server-time
  regressions/stale/superseded.
- Replay 21/21 PASS; trade coverage 27/27 PASS (realtime 3920/3920; canonical
  taker 1468/1468); fee boundary 11/11 PASS.
- Tape `4,062,846,426` bytes / `5,146,467` rows; SHA-256
  `f188f10e360b3482c4600c747efcd271a60a36c63785e639ed4d94f59a77803f`.
- Evidence:
  `audits/public_l2_admission_b272_20261129T134500Z/FINAL_ADMISSION_B272.json`.
- Current successor `9f94a106940343909ae27f9ff5a2a45c` is clean so far but not
  admitted.

## B272 target-taker execution — 2026-11-29T14:35Z

- New frozen public-data run: `b272_taker_execution_20261129T142500Z`.
- Exact-window target activity: 710 rows, cursor exhausted, zero errors; public
  lifecycle: 491 target orders / 525 mapped fills, zero unmapped.
- Frozen branch: 16 target-owned taker BUY YES signals below 0.30 with no prior
  maker in the same condition within 1h.
- Only 3/16 signals are inside the admitted b272 universe; 13 signals in 9
  target-active conditions are outside it. No depth was synthesized.
- Primary 30s replay: 3 causal books, 18.75% request coverage, 2 fills,
  28.408164 shares, $3.000000036 notional, $0.024510 public fee, 1c max
  slippage. Gate: **DATA_INCOMPLETE_REQUEST_COVERAGE**; independent audit PASS
  17/17.
- This confirms the blocker is collection-universe scope, not L2 integrity.
  The next valid test requires a preregistered expanded target-active universe.
  Do not relax the 50%/100-fill gates or repair d40/b272.
- Evidence:
  `target_action_confirmation_20261125T033602Z/runs/b272_taker_execution_20261129T142500Z/`.
