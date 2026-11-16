# Stage DO — Legacy H-073 Window Revalidation Harness

**Status:** offline tooling and tests complete; live re-fetch intentionally not run  
**Production:** NO-GO  
**Orders / signatures / credential reads:** 0 / 0 / 0  
**H-073 forward outcomes inspected:** No

## Question

Can the 358 pre-fix `empty_confirmed` H-073 activity windows be re-fetched after
the observer closes with the fixed fetcher, compared byte-for-byte by
`data_sha256` and row count, and assembled into a derived artifact that the
frozen H-082 evaluator can read without modifying the original artifact?

This is a data-integrity and replay-engineering question. It is not a behavior,
PnL, execution or strategy test.

## Hypotheses

- **H-084**: a deterministic, resumable revalidation harness can select every
  schema-v5 `empty_confirmed` window, re-fetch it through the fixed schema-v6
  fetcher, require exact `data_sha256` and row-count equality, and refuse to
  build a derived artifact on any mismatch.
- **H-085**: `target_cached_paper_copy.run_probe_async` can guarantee
  `market_stream.stop()` on direct-library cancellation and exceptions without
  changing the CLI or probe semantics.

## Scope

- Offline code and synthetic fixtures only in this cycle.
- One metadata-only dry run against the live `ACTIVITY_WINDOWS.jsonl` to freeze
  the current selection key list and count. No activity row contents, outcomes,
  books, positions or PnL were inspected.
- The actual H-073 re-fetch runs only after the observer exits at
  `2026-11-18T20:00:00Z`.

## Gates

1. Focused tests: all pass.
2. Full project suite: all pass, skips reported, no swap.
3. Synthetic end-to-end: match builds a derived artifact, mismatch refuses it.
4. Original artifact bytes remain unchanged.
5. Derived artifact's legacy records pass the evaluator's
   `terminal_proof_status == COMPLETE` gate.
6. H-082 amendment-2 preflight: all four code hashes and the prereg sidecar match.

## Prohibitions

- No live order signing or submission.
- No credential read.
- No H-073 outcome/PnL inspection.
- No modification of `target_h073_forward_evaluator.py` or
  `target_conversions.py`; the H-082 one-use freeze is untouched.
- No re-fetch of H-073 activity in this cycle.
- No claim that the current 358-window count is final; the observer is still
  appending windows.

## Outputs

- `scripts/revalidate_h073_windows.py`
- `scripts/test_revalidate_h073_windows.py`
- `scripts/preflight_h082_freeze.py`
- `scripts/test_preflight_h082_freeze.py`
- modified `scripts/target_cached_paper_copy.py` cleanup guard
- this artifact, including the metadata-only selection snapshot and post-close
  runbook
