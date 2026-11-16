# H-082 / T-137 — H-073 Forward Evaluator, Amendment 1

**Status:** `FROZEN_BEFORE_H073_FORWARD_OUTCOME_INSPECTION_AMENDMENT_1`
**Production:** **NO-GO**
**Orders submitted / signatures / credential reads:** 0 / 0 / 0
**H-073 forward outcomes inspected:** **No**

## Why this amendment exists

The original H-082 artifact

`artifacts/stage_dl_h082_h073_forward_evaluator_20261115T214259Z`

is preserved byte-for-byte.  A code audit performed before the H-073 close
changed the evaluator, its tests, and the conversion decoder/test.  The original
`frozen_code` hashes therefore no longer describe the current worktree.

This amendment re-freezes the code **before any H-073 forward outcome is
inspected**.  It does not change gates, cohort, first window, book age, sample
selection, ladder ordering, inventory rules, settlement rules, or trial budget.

## Audit fixes frozen here

1. Conversion bit values are parsed with `Decimal`; fractional, negative or
   non-finite bit indices are rejected instead of silently truncated by
   `int()`.
2. Artifact-relative paths for activity and universe pages reject absolute
   paths, `..`, and symlink/resolve escapes.
3. Malformed JSONL is retained as `DATA_JSON_INVALID` instead of aborting the
   whole evaluation without a typed result.
4. Decoded conversion rows are independently bound to the event slug and to the
   event's `negRiskMarketID` inside `inventory_path`; a row decoded for another
   neg-risk ladder fails closed.
5. Forward-coverage output now records `terminal_proof_counts` and
   `legacy_empty_confirmed_windows`.

## Important audit finding carried forward

The pre-fix activity fetcher
(`scripts/fetch_activity_window.py`, before 2026-11-16) used a local cursor
adapter that invented the terminal empty page: when the server's last real page
had `has_more=false`, the adapter returned a cached empty list for the next
offset and counted three "empty confirmations" without any HTTP request.
Existing H-073 receipts therefore report `next_offset_proof=empty_confirmed`
with `terminal_confirmations=3` that are not independent server observations.

The fetcher is fixed for all future windows: a real `has_more=false` now yields
`next_offset_proof=cursor_exhausted`, `terminal_confirmations=0`, and zero
fabricated requests.  Pre-fix H-073 windows remain explicitly counted as
`legacy_empty_confirmed_windows`; before any final behavior verdict they need a
post-close re-fetch/hash revalidation.  This is a data-integrity requirement,
not a change to the evaluation gates.

## Current test evidence

- Focused evaluator + decoder: **37 passed** (`TEST_FOCUSED.log`).
- Full project suite: **3227 passed, 5 skipped** in 172.60 s
  (`TEST_FULL_SUITE.log`), peak RSS 1.70 GiB, swap 0.
- No forward outcome was read or used to choose any of these changes.

## Files

- `PREREG_AMENDMENT_1.json` — unchanged evaluation contract plus amendment
  provenance and current code hashes.
- `CODE_FREEZE_AMENDMENT_1.json` — current code and test-log hashes.
- `PREREG_SHA256` — hash of the amendment prereg.
- `PROTOCOL.md` — original protocol text (unchanged).
- `TEST_FOCUSED.log`, `TEST_FULL_SUITE.log` — raw test output.
- `SHA256SUMS.txt` — artifact manifest.
