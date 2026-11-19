# Stage DS / H-089 — H-073 post-close integrity audit

**Status:** `DATA_INCOMPLETE`
**Verdict:** `DATA_INCOMPLETE_REVALIDATION_MISMATCH`
**Production:** NO-GO
**H-082/T-137 evaluator runs:** 0

## Result

The launchd restart loop was stopped and reconciled. H-073 reached its frozen
activity end with zero post-end activity rows, but the restarts appended
**224,957** post-end book rows and **59** post-end attempts. The source bytes are
preserved and the new book-freeze tool is tested, but no derived artifact was
built because legacy-window revalidation failed first.

Post-close re-fetch attempted all **358** selected legacy windows:

| status | windows |
|---|---:|
| MATCH | 340 |
| MISMATCH_SHA | 11 |
| MISMATCH_SHA_AND_ROWS | 7 |

The re-fetched files are a superset: **51** added core-row occurrences, **0**
removed, and **15** metadata-only row changes. **45** added core keys are absent
from the original H-073 activity union; the other 6 appear elsewhere in that
union at window boundaries. The missing 45 include 28 TRADE, 9 MERGE and 8
CONVERSION rows immediately before the forward start.

This is an activity-completeness failure, not a tuning opportunity. The derived
artifact was correctly refused, conversion decode did not run, final input
preflight did not run, and the one-use H-082 evaluator was not run.

## Verification

- Focused tests: **96 passed**
- Full suite: **3,272 passed / 5 skipped**
- H-082 code freeze: **all_match=true**
- Independent H-089 audit: **18/18 PASS**
- Source preflight: **11/14**, with the book gate correctly rejecting all
  post-end rows and attempts
- Source activity SHA-256:
  `5d6ebf17d162dc45e627c903125fa28a3affb502ed25439ef83c39685f75cc0f`
- Source artifact hashes unchanged before/after revalidation

## Decision

The H-073 forward sample cannot authorize the frozen H-082 evaluator. Do not
repair it by post-hoc filtering or substitution. Start a new independent forward
observation with a collector that unloads launchd atomically at the frozen end
and proves complete activity indexing before close.
