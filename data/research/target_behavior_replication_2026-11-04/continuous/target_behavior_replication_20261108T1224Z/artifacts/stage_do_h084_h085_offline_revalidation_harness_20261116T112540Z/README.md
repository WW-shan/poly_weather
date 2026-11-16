# Stage DO — Legacy H-073 Window Revalidation Harness

**Verdict:** `OFFLINE_REVALIDATION_HARNESS_SUPPORTED_PENDING_POST_CLOSE_EXECUTION`  
**Production:** **NO-GO**  
**Orders / signatures / credential reads:** 0 / 0 / 0  
**H-073 outcomes inspected:** No  
**H-082/T-137 evaluator runs:** 0

## What changed

- Added `scripts/revalidate_h073_windows.py`: selects every schema-v5
  `empty_confirmed` window, re-fetches it with the fixed schema-v6 fetcher,
  requires exact `data_sha256` and row-count equality, journals every attempt,
  resumes cleanly, and builds a derived artifact only when every window matches.
- Added `scripts/preflight_h082_freeze.py`: verifies the four H-082 amendment-2
  code hashes and the prereg sidecar before the one-use evaluator run.
- Fixed `target_cached_paper_copy.run_probe_async` so direct-library callers
  always stop `market_stream` on cancellation or exception. The CLI path was
  already bounded by `asyncio.run`; this closes the library-call gap.

## Verification

- Focused tests: **101 passed**.
- Full suite: **3244 passed, 5 skipped** in 175.96 s; peak RSS **1,704,296,448**
  bytes; swap **0**.
- Independent audit: **14/14 checks passed**, including synthetic exact-match
  build, mismatch refusal, source-artifact immutability, and evaluator
  terminal-proof acceptance.
- H-082 preflight at snapshot: all four code hashes and the prereg sidecar match.

## Important boundary

This cycle did **not** re-fetch the live H-073 windows. The observer is still
running to `2026-11-18T20:00:00Z`. The metadata-only selection snapshot contains
**358** legacy windows at 2026-11-16T11:25:40Z; the final count must be selected
again after close. Do not hardcode 357 or 358.

The actual post-close sequence is in `POST_CLOSE_RUNBOOK.md`. If any legacy
window fails exact hash or row-count equality, record `DATA_INCOMPLETE` and do
not run the one-use H-082 evaluator.
