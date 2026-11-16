# Stage DR — H-088 Stage CJ/BL Prior-Anchor Revalidation

**Status:** COMPLETE WITH REVIEW BOUNDARY  
**Production:** NO-GO  
**Orders / signatures / credential reads:** 0 / 0 / 0  
**H-082/T-137 evaluator runs:** 0  
**Forward behavior or PnL evaluated:** No

## Question

Are the Stage CJ activity windows that form the frozen H-082 prior-history
anchor byte-identical on re-fetch, and if not, is the semantic anchor complete
without lost transaction identities or missing economic rows?  The same audit
is applied to Stage BL, the lookback source used to build Stage CJ.

## Hypothesis

**H-088:** every COMPLETE legacy WindowEvents entry with schema version <= 5 and
`next_offset_proof = empty_confirmed` can be re-fetched with the fixed schema-v6
cursor fetcher and compared both byte-for-byte and as a deduplicated semantic
anchor.  A semantic anchor passes only when the normalized anchor-key sets are
equal, no rows remain unpaired, and every field difference is explicitly
classified.  The audit must never silently relabel a non-identical result as
byte-clean.

## Scope

- Stage CJ: 224 legacy windows, activity coverage
  `2026-11-09T15:05:00Z` through `2026-11-12T15:05:00Z`.
- Stage BL: 26 legacy windows, activity coverage
  `2026-11-08T15:05:00Z` through `2026-11-09T15:05:00Z`.
- Source bytes are the frozen ACTIVITY_ALL anchors and their original
  WindowEvents/receipts.
- The semantic anchor key is
  `(timestamp, type, transactionHash, conditionId, asset, side, size, usdcSize)`.
- Re-fetched rows are deduplicated only for semantic comparison; duplicate and
  raw row counts remain reported.

## Execution Rules

1. Select only COMPLETE schema-v5 `empty_confirmed` windows.
2. Re-fetch each window through the fixed schema-v6 fetcher.
3. Preserve every attempt and result, including exact hash and row-count
   mismatches.
4. Require exact anchor-key multiset equality and zero unpaired rows for a
   semantic pass.
5. Classify all field drift; flag MERGE `outcome` drift for review.
6. Keep the original ACTIVITY_ALL bytes and require their frozen SHA-256 in the
   H-082 input preflight.
7. Do not evaluate PnL, settlement, forward behavior or strategy economics.

## Gates

- all selected windows attempted and journaled;
- no missing staged window files;
- normalized anchor-key sets equal;
- no anchor-key-only or unpaired rows;
- field-difference counts reproducible from the raw comparison;
- H-082 preflight source binding passes;
- focused and full test suites pass;
- manifest hashes verify.

## Outcome Boundary

The result is `SEMANTIC_MATCH_WITH_REVIEW_FIELDS`, not `EXACT_MATCH`.  The source
data is not byte-identical.  Ten Stage CJ `outcomeIndex` values were backfilled
from `999` to `0/1`, one Stage CJ CONVERSION gained metadata, and one MERGE in
each stage changed `outcome` from `Yes` to an empty string.  MERGE `outcome` is
retained as a review field because the H-082 evaluator and the inventory replay
must not be assumed equivalent merely because the anchor keys match.

The H-082 input preflight may accept this semantic boundary only while also
requiring the original frozen ACTIVITY_ALL hash.  H-088 does not authorize the
one-use evaluator and does not constitute an independent forward result.

## Preregistration Boundary

`PREREG.json` is a retrospective execution-identity record.  It was not created
before the re-fetch and must not be described as a pre-registered test.  The
frozen inputs, fixed fetcher, explicit comparison rules and preserved failures
are the basis for auditability here.

## Outputs

- `stage_cj/REVALIDATION.jsonl` and `stage_bl/REVALIDATION.jsonl`
- `stage_cj/UNION_AUDIT.json` and `stage_bl/UNION_AUDIT.json`
- `H088_ANCHOR_AUDIT.json`
- `SOURCE_AUDIT.json`
- `H082_PREFLIGHT_WITH_H088.json`
- `AUDIT.json`, `SUMMARY.json`, `RUN_STATUS.json`, `SHA256SUMS`
- `RUNBOOK.md` for the post-close H-082 path
