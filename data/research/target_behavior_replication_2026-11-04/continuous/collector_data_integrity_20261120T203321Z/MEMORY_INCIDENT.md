# Memory Incident — 2026-11-20T20:43Z

## Observation

- The agent launched a full-day L2 replay while the collector was already running.
- The first replay implementation buffered every delta that arrived before an initial book. Tail replay reached ~185万 pending deltas and the process reached ~826MB RSS.
- The process was terminated; the collector stack was already failing network fetches and was then stopped gracefully.

## Resolution

- `L2Replay` now has per-token and global bounded pending queues, with explicit drop/cap counters.
- Full-day replay after the fix peaked at ~150MB RSS and completed with no bad JSON/invalid events.
- The generator's RSS watcher stops a replay above 1.2GB.
- Collector is stopped pending a working CLOB route; CLOB/Data API currently return HTTP 451 through the configured Korea proxy.

## Evidence

- `data/research/strategy_lab/audits/l2_replay_20261120.json`
- `data/research/strategy_lab/audits/l2_replay_20261120.maxrss`
- `docs` and collector logs remain untouched.

## Follow-up audit — 2026-11-20T21:21:38Z

The replay queue was the trigger, but the live L2 cache had the same class of
latent risk: it bounded each token at 5,000 buffered deltas without a global
bound. With 3,294 registered tokens, the theoretical pending count was more
than 16 million events while the stream had no initial books.

The production cache now has:

- a 100,000-event global pending cap;
- the existing 5,000-event per-token cap;
- oldest-first global eviction, so newer deltas are retained;
- explicit per-token, global-cap and total drop counters;
- `cache_stats` in `l2_status.json` on every status publish;
- fail-closed collector health when any buffered delta was dropped.

Verification:

- synthetic 200,000-event pressure test: pending stayed at exactly 100,000;
- synthetic pressure-test maximum RSS: 141,705,216 bytes (~135 MiB);
- full pytest suite: 3,408 passed, 5 skipped;
- full `compileall` and `git diff --check`: pass;
- live collector tree at 21:21Z: about 278 MB total, L2 worker about 85 MB;
- system memory free: 81%; swap use stable at 704 MB.

The running collector was started before this code change, so it will not emit
the new `cache_stats` until the next authorized restart. Do not restart while
CLOB/Data API still return HTTP 451 through the configured route.

## Follow-up audit — 2026-11-21T03:36:13Z

### Test-process spike (resolved)

- Suspect test: `scripts/test_batch_summary.py::test_conclusion_ready_rejects_nonterminal_marker`.
- Pre-fix full-suite maximum RSS: **1,805,697,024 bytes**.
- Cause: `conclusion_ready()` and `final_gate()` called `enrich_rows()` before
  rejecting a non-terminal `.done` marker. `cohort_batch_pnl()` also built suffix
  and print maps before checking that both arm files existed.
- Fix: structural fail-closed checks run first; both arms (`events.jsonl` and
  `state.json`) are validated before replay enrichment.
- Post-fix full suite: **3,452 passed, 5 skipped**, 171.09 s, maximum RSS
  **723,402,752 bytes**, **0 swaps**. Reduction: **59.9%**.
- Audit: `audits/full_suite_memory_after_shutdown_fix_20261121T031529Z/`.
  `SHA256SUMS` digest:
  `7aeb7f4b675c93eba32a12ebf1d2d46307596a097e93cb57cebb14d6dd20b1b7`.

### Shutdown budget (resolved)

- Real SIGTERM exposed a launchd five-second exit risk while a child delayed
  shutdown.
- Fix: shared four-second `STOP_DEADLINE`, stop-aware sleeps, bounded child
  termination waits, and prompt one-shot task cancellation.
- Real restart: parent exit **3.272 s**, old children **0**, launchd families
  **1**, verdict **PASS**.
- Audit: `audits/sigterm_restart_latest_code_20261121T031456Z/`.
  `SHA256SUMS` digest:
  `a88a20d6c484bf26b0fd354ada6ba30096187f6690175de6c529a03859784cf7`.

### Live collector soak (memory bounded on the error path)

- Window: `2026-11-21T03:19:03Z` through `03:34:01Z`; 15 minutes, 90 samples.
- Single PID family throughout: parent 70207, recorder 70214, sweeper 70215,
  L2 70216, resolution 70391.
- Tree RSS: first 293,040 KiB; median 303,824 KiB; maximum 344,720 KiB;
  last 309,232 KiB. Parent footprint 42 MiB current / 78 MiB peak.
- L2 pending events and cache drops stayed at 0.
- System free memory stayed 78–80%; swap usage began at 1,072.25 MiB and fell
  to 1,032.19 MiB. It did not grow with collector RSS.
- Audit: `audits/live_memory_soak_after_restart_20261121T031903Z/`.
  `SHA256SUMS` digest:
  `739465bf05cb3a29d4cb6715bc1dc14e42a68d481c6a3f9c21405a471b85a2bd`.

### Interpretation boundary

This soak exercised the current HTTP-451 error path, not live market-data
processing. The collector is not the source of the user-visible spike, but a
new live-data soak is still required after CLOB access is restored. The data
verdict remains **DATA_INCOMPLETE / NO-GO**: L2 readiness 0/2,204 and zero market
events, with only session boundaries in the tape.

### Targeted regression evidence

A post-fix rerun of the four structural/preflight tests reported **4 passed in
0.03 s**, maximum RSS **43,974,656 bytes**, peak footprint **33,767,976 bytes**,
and **0 swaps**. Audit:
`audits/targeted_memory_regression_20261121T033717Z/`; `SHA256SUMS` digest
`0bf8d5af3dee8c4685671c16849a27d646b78ef87639367dbc9eb5a8d277cb6c`.

## Current recheck — 2026-11-21T04:24:38Z

- Live checks: 19 samples / 91.546 s; parent 84288 stable; core children 3; family RSS 231,952–277,088 KiB; free 80%; swap flat at 1,024.19 MiB; status 2,837–3,605 bytes; drops/pending 0.
- Audit: `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/live_memory_recheck_20261121T042139Z` (`SHA256SUMS` digest `ff5f6612699a9616bf6a72c09caba7740835631761d98320ccd2d045e6a73c8b`).
- The macOS resource diagnostic `Python_2026-11-21-110003_MacBook-Air.diag` records **disk writes**, not memory exhaustion: 2,147.75 MB over 12,598 s, action `none`; it is not evidence of a live collector RSS leak. No recent Jetsam report was found.
- Current failure is external: direct CLOB/Data API timeouts and proxy HTTP 451; L2 readiness remains 0/2,204 with no market events.

## Audit-scan incident — 2026-11-21T11:52:05Z

- The user-visible memory spike was reproduced in two **audit-only** Python
  processes, not in launchd parent 84288 or the collector children. `ps` showed
  PIDs 42943/42944 with RSS 8,496/1,906,640 KiB; they held the 52.3 GB
  `events_20261120.jsonl` and 11.8 GB `events_20261119.jsonl` files open.
  `top` reported a 21G memory figure for PID 42944. Both were parented by the
  Codex process and were terminated after file-descriptor verification.
- At peak, the system reported 164M unused, 8,247M compressor pages and
  5,497.31M swap. After termination, the first follow-up showed roughly 4.96G
  used, 11G unused and 1,988.25M swap; the collector family never restarted.
- A 5-minute post-kill soak (audits/l2_reconnect_memory_soak_20261121T194500Z) collected 60 samples. Family RSS was
  202,624–234,000 KiB (median 228,720), L2 RSS 91,408–91,664 KiB, status
  2,839–3,790 B, with no cache drops/pending deltas. `vmmap` measured a 55.1M
  physical footprint (87.9M peak) for the L2 worker.
- The ephemeral resolution child changed PID several times and is separate
  from the L2 process. No evidence of a live collector memory leak was found in
  this window. This remains a **memory-only** verdict: ready is 0/2,632 and no
  market events are available while the network route is blocked.
- Samples SHA256: `57cb0bcd0eb7570e5057b281d4780944455c23abbed2731680e7d9dadfdafae2`. Audit note SHA256: `9af955c090d603eb00a4cd771ef209259c636d0ff6a7a458f9acb6df193a8d2c`.

## Completed-replay recheck — 2026-11-21T12:20Z

- The 52,259,785,261-byte `events_20261120.jsonl` replay completed in
  **454.98 s**. `/usr/bin/time -l` reported maximum RSS
  **180,322,304 bytes (~172 MiB)**, peak memory footprint **171,541,104
  bytes**, 0 swaps, 0 block input/output operations. This is bounded, not a
  leak, and the replay process is no longer running.
- The replay summary is `replay.json` SHA256
  `aba56687a8d787e047ef9fcba0770ea1d5145fd34cdd120231d74d8c2e9e40f8`;
  its `SHA256SUMS` digest is
  `81d5eff97d295b4173f91dfc1d080f078532bb586624be0bbc3d1ec47337436d`.
  The replay hit its explicit 100,000-event global and 256-event per-token
  pending caps.
- A separate 60-sample, 64.37-second collector-only soak after replay kept the
  family at four PIDs throughout. Family RSS was 209,360–228,640 KiB; L2 RSS
  was 76,864–91,472 KiB; `kern.memorystatus_level` stayed 81; swap declined
  from 1,364.25 to 1,356.25 MiB; no historical tape scan process appeared.
  Audit: `audits/collector_memory_after_replay_20261121T201600Z/`;
  `SHA256SUMS` digest
  `819c536ac1bfa8a104b265086977339dbf283779b14ca830edd6846ee1796ebd`.
- The macOS `JetsamEvent-2026-11-21-194029.ips` report was not a collector
  kill: the only per-process-limit victim was `knowledgeconstructiond`
  (PID 68900), `largestProcess` was WindowServer, and the report recorded
  10,554,327,040 free bytes. Report SHA256:
  `ea8790e7ddc331ab83699074c31af41ece1ea725f10199e37f81e0ab01970b7a`.
- Replay completion is **memory evidence only**. The same run reports
  6,115,193 pending deltas dropped, 7,366,229 deltas without an initial book,
  19,315,521 server-time regressions, 0 verified/complete sessions and
  `coverage_complete=false`. These are data-integrity failures, not memory
  failures.
- Network recheck at 12:20Z: direct CLOB and Data API connections timed out
  after 3 s; the local proxy at `127.0.0.1:10808` returned HTTP 451
  (`error code: 1026`). L2 readiness remained 0/2,632 and the current-day tape
  had no market events.

**Verdict:** the reported spike was caused by external audit scans, and both
the bounded replay and the live collector were memory-stable in this window.
The data and backtest gates remain **DATA_BLOCKED / NO-GO**.


## Latest bounded soak — 2026-11-21T13:09:22Z

- A 60-sample, four-minute collector soak at audits/memory_recheck_20261121T130027Z showed family RSS
  192,624–247,296 KiB
  (median 211,488), L2 RSS
  86,416–92,608 KiB, and
  L2 peak footprint 90112 KiB. Pending and
  drop counters stayed at zero; no historical tape scan appeared.
- Swap moved only from 1182.56 to
  1166.56 MiB; free-memory level stayed 83–84%.
  The ephemeral resolution child explains temporary family RSS additions.
- `SHA256SUMS` digest: `0d445fc0d83bca37ab0a603948e3b812bc7c6841bdb53cae0422292e637bc453`. This is **memory evidence only**, not a
  market-data or backtest-completeness proof.
