# Target Behavior Replication — Authoritative Status

- **As of:** 2026-11-16T18:30:00Z
- **Target:** `0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D`
- **Active mission:** `continuous/target_behavior_replication_20261108T1224Z`
- **Production:** **NO-GO**
- **Orders submitted:** **0**
- **Live-account orders signed:** **0**
- **Credential values read:** none

This status supersedes `RESEARCH_STATUS_2026-11-10.md` and the earlier
2026-11-16 checkpoint. It does not authorize live money and does not convert
data-integrity evidence into replication success.

## Active public-data process

| stage | purpose | process | latest evidence |
|---|---|---|---|
| Stage DK / H-073 | independent post-Stage-CJ forward behavior and L2 observation | RUNNING, launchd `com.polyweather.stage-dk-h073-a6`, PID 3595 | resumed after a SIGTERM interruption; activity gap backfilled from `2026-11-16T18:08:31Z`; frozen end `2026-11-18T20:00:00Z`; legacy windows remain subject to post-close revalidation |

## Cycle 102 result — H-088 prior-anchor audit

`Stage DR / H-088` re-fetched all legacy schema-v5 `empty_confirmed` windows for
the Stage CJ prior anchor and its Stage BL lookback source.

| stage | windows | exact | SHA-only | SHA+rows | raw rows | unique anchor rows |
|---|---:|---:|---:|---:|---:|---:|
| Stage CJ | 224 | 209 | 10 | 5 | 19,265 | 19,242 |
| Stage BL | 26 | 24 | 2 | 0 | 7,543 | 7,541 |

- Stage CJ: 19,242 unique anchor rows equal the frozen aggregate's 19,242.
- Stage BL: 7,541 unique rows equal the aggregate's 7,541.
- Zero anchor-key-only rows; zero unpaired rows.
- Verdict: **`SEMANTIC_MATCH_WITH_REVIEW_FIELDS`**, not byte identity.
- Review fields: 10 Stage CJ `outcomeIndex` backfills, 3 metadata enrichments,
  2 MERGE `outcome` drifts (`Yes -> ""`).
- The frozen Stage CJ `ACTIVITY_ALL` hash
  `cb88359be81dd7da6d5b309bd9397c90288ceedc25fc912f5e3d61dc9b658a16` remains
  mandatory in the H-082 input preflight.

Verification: H-088 focused **87 passed**; H-073 observer/resume **12 passed**;
full suite **3,263 passed / 5 skipped** in 172.14 s; independent audit **41/41**.
The pre-close H-082 input preflight is **11/14**, `ready=false`, with exactly the
expected coverage and legacy-terminal-proof failures.  The H-082/T-137 evaluator
has **0 runs**.

Artifact: `artifacts/stage_dr_h088_stage_cj_legacy_revalidation_20261116T122650Z`
(`SHA256SUMS`:
`552df0f82f6d42634ba93f6b7b990d3fcc42341dcdcd6e23663bb88099c3923b`).

## H-073 interruption and resume

PID 80905 received SIGTERM at `2026-11-16T18:09:12Z` during an aborted agent
turn.  Attempt 5 correctly refused a direct restart because the pre-close H-084
fix changed the activity-fetcher hash.  `PREREG_AMENDMENT_3.json` and the
hash-bound `observer_resume.py` allow only that one input replacement while
leaving `observer.py` byte-for-byte unchanged.

Attempt 6 (PID 3595, label `com.polyweather.stage-dk-h073-a6`) resumed with the
same frozen end.  The activity gap was backfilled; the corresponding book gap
was not synthesized.  All pre-restart windows remain subject to H-084
revalidation.

## After H-073 closes

1. Confirm the observer is terminal and snapshot `ACTIVITY_WINDOWS.jsonl`.
2. Run the Stage DO harness for every selected legacy window.
3. Run `scripts/preflight_h082_inputs.py` with both
   `--prior-anchor-audit <H088>/H088_ANCHOR_AUDIT.json` and
   `--prior-anchor-audit-dir <H088>`.
4. Require `ready=true` and all 14 checks to pass.
5. Run the frozen H-082/T-137 evaluator exactly once and record the result even
   if `DATA_INCOMPLETE`; do not retune or rerun.

## Residual unknowns

- MERGE `outcome` field drift and `outcomeIndex` backfills remain explicit review
  boundaries; no claim of byte identity or downstream equivalence is made.
- Final H-073 legacy-window count remains unknown until close.
- Conversion-minted YES cost basis and live/paper cost-basis parity remain
  `DATA_BLOCKED`.
- Maker placement/cancel/queue and wallet-attested final positions remain
  `DATA_BLOCKED`.
- Funded E2E remains `EXTERNAL_BLOCKED`.
