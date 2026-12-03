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

