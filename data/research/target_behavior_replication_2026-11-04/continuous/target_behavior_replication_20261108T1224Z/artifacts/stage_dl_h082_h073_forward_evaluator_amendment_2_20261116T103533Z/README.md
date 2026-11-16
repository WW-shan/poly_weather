# H-082 / T-137 — H-073 Forward Evaluator, Amendment 2

**Status:** `FROZEN_BEFORE_H073_FORWARD_OUTCOME_INSPECTION_AMENDMENT_2`
**Production:** **NO-GO**
**Orders / signatures / credential reads:** 0 / 0 / 0
**H-073 forward outcomes inspected:** **No**

## Supersession

- Original: `artifacts/stage_dl_h082_h073_forward_evaluator_20261115T214259Z`
  (preserved byte-for-byte; code freeze stale).
- Amendment 1:
  `artifacts/stage_dl_h082_h073_forward_evaluator_amendment_20261116T101824Z`
  — `INVALIDATED_BY_CODE_CHANGE_BEFORE_OUTCOME_INSPECTION`.
- This Amendment 2 is the current freeze.

## Why Amendment 2

Amendment 1 fixed the evaluator/decoder input checks.  A further audit found
that pre-fix H-073 activity receipts (schema v5) claim three terminal empty
confirmations that the old cursor adapter fabricated locally.  New fetcher
receipts use schema v6.  The evaluator now:

- classifies `schema_version < 6` + `next_offset_proof=empty_confirmed` as
  `LEGACY_EMPTY_CONFIRMED_UNVERIFIED`;
- accepts v6 `empty_confirmed` and `cursor_exhausted` as server-backed;
- requires `terminal_proof_status == COMPLETE` for `sample_status=COMPLETE`
  and any behavior verdict.

No gate, threshold, cohort, window, book age, feature, ladder ordering,
inventory rule or trial budget changed.  No H-073 outcome was inspected.

## Required post-close step

The H-073 artifact currently has 357 legacy v5 `empty_confirmed` windows.  They
must be re-fetched with the fixed fetcher and hash-compared after close, then a
revalidated artifact must be evaluated.  The original artifact remains
untouched.

## Test evidence

- Focused evaluator + decoder: **39 passed**.
- Full suite: **3229 passed, 5 skipped** in 177.39 s; peak RSS 1,768,570,880
  bytes; swap 0.

## Files

- `PREREG_AMENDMENT_2.json`, `CODE_FREEZE_AMENDMENT_2.json`, `PREREG_SHA256`
- `PROTOCOL.md` (unchanged)
- `TEST_FOCUSED.log`, `TEST_FULL_SUITE.log`
- `SHA256SUMS.txt`
