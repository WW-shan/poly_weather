# H-089 — H-073 post-close integrity audit

**Production:** NO-GO
**Orders submitted / live-account signatures / credential reads:** 0 / 0 / 0
**H-082/T-137 evaluator runs before this audit:** 0

## Question

Can the H-073 forward artifact be brought to a fail-closed input state for the
already-frozen one-use H-082 evaluator after the observer was observed restarting
past its frozen end?

This is an infrastructure and data-integrity audit. It does not inspect PnL,
settlement outcomes, fees, fills or news. It does not retune H-082.

## Discovery

- H-073 frozen activity end: `2026-11-18T20:00:00Z` (`1795032000`).
- The observer wrote its first `COMPLETE` event at `2026-11-18T20:31:06Z`.
- The launchd job then restarted the observer repeatedly. The event log contains
  **64 START / 59 COMPLETE / 2 STOP**, with 59 STARTs and 58 COMPLETEs after the
  first COMPLETE. The final event is an unmatched START for PID 26520.
- `launchctl remove com.polyweather.stage-dk-h073-a6` removed the job. A fresh
  check found zero matching launchd jobs and zero `observer_resume.py` processes.
- `OBSERVER_STATE.json` ends with `status=RUNNING` because the final restart
  overwrote its terminal fields. The file is preserved but is not treated as
  current process truth.
- Activity data reached the frozen end and contains zero post-end rows.
- Repeated restarts appended **224,957** post-end book rows and **59** post-end
  attempts. No post-end attempt is `COMPLETE`.

## Source identity

- Source artifact:
  `artifacts/stage_dk_h073_post_stage_cj_forward_observer_20261115T1941Z`
- Final `ACTIVITY_WINDOWS.jsonl` SHA-256:
  `5d6ebf17d162dc45e627c903125fa28a3affb502ed25439ef83c39685f75cc0f`
- Selection manifest must bind the same hash before revalidation.
- The source artifact and all post-end bytes remain untouched.

## Required gates

1. No observer process and no matching launchd job are present.
2. Final activity hash equals the selection hash and the source file remains
   stable through revalidation.
3. Every selected legacy window is re-fetched with schema-v6 terminal proof and
   matches the archived `data_sha256` and row count exactly. Any mismatch stops
   the pipeline.
4. A derived artifact is built only by the revalidation harness. That artifact
   then has every book row and attempt with `snapshot_ts > 1795032000` excluded.
5. In the derived artifact, at least one in-range `COMPLETE` book attempt exists,
   every complete attempt that returned rows has a non-null snapshot ID, and
   every returned complete snapshot ID has matching rows.
6. `preflight_h082_inputs.py` reports **14/14** checks and `ready=true` with the
   H-088 prior-anchor audit arguments.
7. Only then may the frozen H-082/T-137 evaluator run, exactly once. Any
   failure is recorded as `DATA_INCOMPLETE`; no retune and no rerun.

## Fail-closed rules

- Do not synthesize missing activity or book rows.
- Do not edit the source H-073 artifact, its receipts, or its post-end bytes.
- Do not treat the stale `OBSERVER_STATE.json` as a terminal event.
- Do not equate an activity row or SHA match with byte identity of a larger
  prior aggregate.
- Do not consume the one-use evaluator until every gate above passes.
- Do not read credentials or submit/sign any order.

## Retrospective disclosure

This document was reconstructed after the restart loop and post-end book rows
were observed. It is **not** a prospective preregistration. Its purpose is to
freeze the remediation and decision rule before the one-use evaluator is run.
H-082's original preregistration remains the evaluator authority.
