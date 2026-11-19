# Target Behavior Replication — Authoritative Status

- **As of:** 2026-11-19T17:50:45Z
- **Target:** `0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D`
- **Active mission:** `continuous/target_behavior_replication_20261108T1224Z`
- **Production:** **NO-GO**
- **Orders submitted:** **0**
- **Live-account orders signed:** **0**
- **Credential values read:** none

This status supersedes `RESEARCH_STATUS_2026-11-16.md`. It does not authorize
live money and does not convert an incomplete sample into replication success.

## H-073 closeout — DATA_INCOMPLETE

H-073 reached its frozen activity end at `2026-11-18T20:00:00Z`
(`1795032000`). The activity stream contains **1,102** window records: **1,098
COMPLETE** and **4 DATA_INCOMPLETE**, with zero rows past the frozen end.

The launchd-submitted observer did not produce a clean process-level terminal
record. After its first `COMPLETE` at `2026-11-18T20:31:06Z`, launchd relaunched
it repeatedly. The event log contains **64 START / 59 COMPLETE / 2 STOP** and
ends with an unmatched START for PID 26520. The job was removed; a fresh check
found **0** matching launchd jobs and **0** observer processes.
`OBSERVER_STATE.json` remains stale at `status=RUNNING` and is not treated as
current runtime truth.

The restart loop appended **224,957** post-end book rows and **59** post-end
attempts. All post-end attempts are partial and remain preserved on disk.

## Legacy revalidation — 340/358 exact

All **358** selected legacy `empty_confirmed` windows were re-fetched with the
fixed schema-v6 terminal proof:

| status | windows |
|---|---:|
| MATCH | 340 |
| MISMATCH_SHA | 11 |
| MISMATCH_SHA_AND_ROWS | 7 |

The source `ACTIVITY_WINDOWS.jsonl` hash stayed
`5d6ebf17d162dc45e627c903125fa28a3affb502ed25439ef83c39685f75cc0f` throughout.
The harness correctly refused to create `revalidated_artifact/`.

Row-level diagnostics found **51 added core-row occurrences and 0 removals**.
**45 added keys are absent from the original activity union**, including 28
TRADE, 9 MERGE and 8 CONVERSION rows immediately before the forward start. Six
other additions are boundary duplicates already present elsewhere. Fifteen rows
differ only in metadata: `eventSlug` (15), `outcomeIndex` (12), `outcome` (2),
`slug` (1) and `title` (1).

The result is **`DATA_INCOMPLETE_REVALIDATION_MISMATCH`**. No derived artifact,
conversion decode, final H-082 input preflight or H-082/T-137 evaluator run
followed. The evaluator remains at **0 runs**.

## Fail-closed controls

- The H-082 book preflight now streams `BOOK_SNAPSHOTS.jsonl` and
  `BOOK_SNAPSHOT_ATTEMPTS.jsonl`. On the 1.8GB source book file it peaked at
  **70,238,208 bytes** RSS and detected all 224,957 post-end rows and 59
  post-end attempts.
- A complete in-range snapshot must have a snapshot ID and matching book rows.
- The book-freeze tool only accepts a revalidated derived artifact, excludes
  rows/attempts after the frozen end, preserves excluded attempts, and does not
  mutate hardlinked source files. It is tested but was not reached in this run.
- H-082 evaluator code freeze remains **all_match=true**.

Verification: focused **96 passed**; full suite **3,272 passed / 5 skipped**;
full-suite peak RSS **1,754,595,328 bytes**, swaps **0**; H-089 audit
**18/18 PASS**.

## Artifacts

- Stage DP revalidation:
  `artifacts/stage_dp_h073_post_close_revalidation_20261119T1225Z`
  (`SHA256SUMS`
  `ae9dfc7555c2d570497617e57f80580e3f287ee0299cd13e1f15d01ac6997021`)
- Stage DS/H-089 audit:
  `artifacts/stage_ds_h089_h073_post_close_audit_20261119T123738Z`
  (`SHA256SUMS`
  `9b88f967ec951fc4399daede37c24c0f1cbda9e980d091446dcfb159ea7e13cd`)

## Current loop policy — historical-only

The user has removed the forward-wait requirement from the strategy loop. The
only long-running process is the single research collector; strategy changes
are evaluated immediately against local historical tape. Do not start a new
three-day forward observer, and do not wait for H-090.

The H-090 observer was stopped by signal before its forward interval began.
Its terminal record is `STOPPED_BY_SIGNAL`, the forward outcome was not
inspected, and the observer lock is released. Its lookback evidence remains
preserved, but it is not an evaluation sample.

## Residual unknowns

- H-073 behavior gates were not evaluated; there is no behavioral verdict.
- H-082 forward behavior, PnL and settlement remain unobserved.
- Live/paper conversion cost-basis parity remains `DATA_BLOCKED`.
- Maker placement/cancel/queue and wallet-attested final positions remain
  `DATA_BLOCKED`.
- Funded E2E remains `EXTERNAL_BLOCKED`.

## H-090 pre-forward amendment — STOPPED_BY_SIGNAL

H-090 completed the 15-window lookback, then was stopped by signal before the
frozen forward start. The preserved lookback is 46,758 raw occurrences, 46,757
unique rows, one exact boundary duplicate and zero metadata conflicts. No
forward outcome was inspected. It must not be restarted or treated as a
completed forward sample.

The closeout harness `post_close.py` enforces the terminal, settle, book-freeze,
conversion, exact 14/14 preflight and one-use claim gates. Focused H-090 tests
are **36 passed**; closeout tests are **15 passed**; full suite is **3,275
passed / 5 skipped** with peak RSS **1,770,569,728 bytes** and swaps **0**. The
H-082/T-137 evaluator and H-090 evaluator remain at **0 runs**.
