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
