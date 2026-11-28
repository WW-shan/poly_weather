# Collector Data Integrity Mission

- **Mission ID:** `collector_data_integrity_20261120T203321Z`
- **Goal thread:** `01a1fa80-b1f3-71b0-b963-bf14b29b7cd7`
- **Mode:** `target-behavior-research` / execution-data audit
- **Status:** PUBLIC_L2_BACKTEST_DATA_ADMITTED / PRIVATE_DATA_BLOCKED
- **Production:** NO-GO

## Requirement (verbatim)

我要你仔细核对，抽查或者真实的检查，数据是否都正确，而不只是看看测试代码都跑通，仔细核对清楚这个采集器是否有任何bug都修复，还有采集的数据是否足够，每次开仓，挂单吃单，是否能准确回测？务必要能够把所有的东西都能回测的程度才算采集足够，什么盘口的数据什么的，你先看看我们正常按照设定好的策略来回测是需要精确到那个级别，然后来验证采集器能否做到。直到整个采集器能正常运行，并收集完美的数据为止。

## Effect

The public collector continuously produces auditable, gap-aware data from which the frozen pair-making strategy can replay order placement, full-book execution, fees, queue assumptions, inventory, merge and official settlement without silently carrying stale or missing state. Authenticated own-order lifecycle evidence is either collected read-only when credentials are explicitly available or reported as an external blocker; it is never fabricated.

## Evidence gates

1. REST book rows preserve server timestamp, response availability time and book hash; no schema-loss.
2. L2 stream sessions have explicit boundaries; reconnects and process-period rollovers cannot be mistaken for a continuous generation.
3. L2 book+delta replay matches independent REST snapshots at comparable hashes and reports gaps, duplicates, unknown events and invalid transitions.
4. Backtest acceptance rejects stale, missing or partial quote inputs using per-fill evidence, not only aggregate PnL.
5. Exact settlement timestamps and winners have provenance and unresolved cases are explicit.
6. A real-data replay can use full displayed depth, not only touch size, for taker and maker queue bounds.
7. Collector restarts load the fixed code and remains healthy under real network conditions.

## Scope and prohibitions

- Read-only public data, local tape, tests and historical replay.
- No order signing/submission and no production credentials.
- Do not delete or rewrite historical tape to make a gate pass.
- Do not weaken thresholds to convert incomplete data into a pass.

## Memory audit checkpoint — 2026-11-21T03:36:13Z

The reported memory spike was traced to the test process, not the live collector.
`scripts/test_batch_summary.py::test_conclusion_ready_rejects_nonterminal_marker`
caused `enrich_rows()` to load the large universe/print replay maps before a
non-terminal marker was rejected. The pre-fix full-suite maximum RSS was
1,805,697,024 bytes. Structural checks now run before enrichment, and both arms
are validated before replay maps are built. The post-fix full suite reported
3,452 passed, 5 skipped, maximum RSS 723,402,752 bytes, and zero swaps.

A separate real SIGTERM probe found and fixed a launchd shutdown-budget bug. The
latest restart completed in 3.272 seconds with no old children and one launchd
collector family. A 15-minute, 90-sample live soak held the collector tree at
288,848–344,720 KiB RSS (median 303,824 KiB), with no PID changes, no L2 pending
events, and no cache drops. The soak was memory evidence only: CLOB/Data API
remained HTTP 451, L2 readiness remained 0/2,204, and the tape contained only
session boundaries. Production remains **NO-GO**.

## Memory/status checkpoint — 2026-11-21T04:09:05Z

The live collector was restarted onto the bounded-status code. The old parent
exited in 3.085 s with no old children and one four-process family; the new L2
status is 3,420 bytes, reports 2,204 missing tokens via a count plus 20 samples,
and carries a manifest digest matching the latest start boundary. The post-fix
full suite passed 3,466 tests with 5 skips, 724,156,416 bytes maximum RSS, and
zero swaps; the system-wide free percentage was 80%, with the live collector
tree at 216,224 KiB. This confirms the earlier multi-GiB spike was in the test
path, while the status list was a separate repeated-write/disk-growth bug now
fixed. Production remains **NO-GO**: the collector has no ready tokens, no market
events, a stale universe, and an external CLOB/Data API route blocker.

## Final verification checkpoint — 2026-11-21T04:19:38Z

Final post-fix evidence: 3,466 tests passed with 5 skips, maximum test RSS
724,156,416 bytes and 0 swaps. A 3-minute live soak kept one parent/one core
family with 186,224–250,320 KiB tree RSS, 79–80% system free, and unchanged
1,024.19 MiB swap. A verified restart removed every old PID by 3.035 s and the
new L2 status was bounded at 2,837 bytes. Final replay found 0 bad JSON, 0
invalid events, 0 stop-boundary disagreements, 0 complete sessions and
`coverage_complete=false`. Production remains **NO-GO** because L2 readiness is
0/2,204, there are zero market events, the universe is stale, the public route
is blocked, and 46 settled conditions still lack exact timestamps.

## Completed-replay memory checkpoint — 2026-11-21T12:20Z

The previously running 52.26 GB replay completed at maximum RSS 180,322,304
bytes and zero swaps; peak footprint was 171,541,104 bytes. A post-replay
60-sample collector soak stayed at four PIDs with 209,360–228,640 KiB family
RSS, 76,864–91,472 KiB L2 RSS, a stable 81 pressure level, and zero concurrent
tape scans. The recent Jetsam report was not a collector kill. The replay's
data counters still show 6,115,193 dropped deltas, 7,366,229 deltas without an
initial book, 19,315,521 server-time regressions, zero complete sessions and
`coverage_complete=false`. Direct network requests time out and the local
proxy returns HTTP 451. Production remains **NO-GO** and data remains
**DATA_BLOCKED**.

## Cycle 10 checkpoint — 2026-11-21T21:00Z

- Async bootstrap now directly awaits the bounded REST coroutine; no thread-owned
  event loop remains.
- Replay receive-order semantics match the live cache: a small server timestamp
  regression may apply in arrival order, but never rewinds the server-time
  watermark and is retained as a session anomaly.
- Focused suite: **187 passed**. Restart removed all old PIDs; new family is
  parent 29644 with children 29646/29647/29648.
- 60-sample soak: family RSS 222,944–247,888 KiB, L2 82,432–95,232 KiB,
  swap 814.5 MiB flat, stable PIDs, zero pending/drop. Audit:
  `audits/restart_post_async_timestamp_fix_20261122T050000Z/`.
- Current-day L2 has 0 market events, 10 start-only sessions and 1 stop-only
  session. L2 readiness 0/3,202; four tokens lack authoritative fee schedules.
- Direct CLOB timed out; proxy returned HTTP 451. Production remains **NO-GO**
  and data remains **DATA_BLOCKED**.

## Session lifecycle / storm checkpoint — 2026-11-22T17:56Z

The recorder now treats a session as durable only after a shard actually connects. Pure transport failures update bounded status only; startup market events are buffered until the start boundary exists; partial-shard and post-start bootstrap failures close an incomplete session with a stop boundary. Replay fails closed on a stop without a matching start, so a partial write cannot be mistaken for a completed session.

Retries now back off exponentially from 2 s to 300 s. A test-only assertion correction was rerun; the final full suite is recorded in STATE.json and the final audit. In the final 120-second live soak the manifest count stayed at **3515**, the tape size stayed at **14,855,394,863 bytes**, and the four-process collector family remained stable. The full suite passed **3665 tests with 5 skips**, max RSS **731,381,760 bytes**, peak footprint **618,185,904 bytes**, and zero swaps.

The upstream CLOB/Data API path remains unavailable (direct timeout, proxy HTTP 451, both WebSocket shards reset). No clean 30-minute session, depth/research pass, or private own-order evidence has been obtained. Production remains **NO-GO** and overall data remains **DATA_INCOMPLETE**.

Evidence: `audits/session_storm_fix_20261122T174656Z/`.

Final post-test live verification recorded in `post_test_live_verification.json`: family [82218,82220,82221,82222], manifests 3515, tape 14,855,394,863 bytes, session_confirmed=false, manifest_path=null, status 3,371 bytes.

## Completion checkpoint — 2026-11-25T02:41:14Z

Public L2/execution-data admission is complete for the frozen ee9d scope:
replay, exact trade coverage, corrected full depth, per-fill depth/fee evidence
and the post-fee full suite all pass. Final evidence:
`data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/FINAL_ADMISSION.json`.

The result does not claim profitability or exact private execution. The frozen
strategy produced 32 full-depth maker fills with complete fee schedules but
realized +$1.74, mark -$10.47, total -$8.72 and unresolved cost $340.27.
Authenticated own-order lifecycle remains DATA_BLOCKED, PnL remains
PNL_PENDING, and production remains NO-GO.

## Final repair checkpoint — 2026-11-25T17:41Z

The collector repair objective is complete for bounded public-data replay.
Natural session `1d8a54943d494af5b109c95860aa3a9c` passed clean-session
admission, replay and trade coverage. The live collector is non-degraded after
fixing quiet-trade liveness and automatic retirement of permanently polluted L2
sessions. Aggregate evidence:
`audits/collector_repair_20261125T061207Z/FINAL_REPAIR_RESULT.json`.

The public scope is **PASS_READ_ONLY_BACKTEST_ADMITTED**. Exact own-order
lifecycle, own queue, partial maker fills, cancel/replace and private fees remain
**DATA_BLOCKED**; PnL remains **PNL_PENDING**; production remains **NO-GO**.
