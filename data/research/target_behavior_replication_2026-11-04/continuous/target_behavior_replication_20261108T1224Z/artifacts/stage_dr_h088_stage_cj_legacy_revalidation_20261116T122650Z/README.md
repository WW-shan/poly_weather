# Stage DR — H-088 Prior-Anchor Revalidation

**Verdict:** `SEMANTIC_MATCH_WITH_REVIEW_FIELDS`  
**Production:** **NO-GO**  
**Orders / signatures / credential reads:** 0 / 0 / 0  
**H-082/T-137 evaluator runs:** 0

## Result

The Stage CJ and Stage BL legacy activity windows are **not byte-identical** on
re-fetch, but their deduplicated semantic anchor is complete:

| stage | windows | exact byte/row match | SHA-only mismatch | SHA + rows mismatch | raw rows | unique anchor rows |
|---|---:|---:|---:|---:|---:|---:|
| Stage CJ | 224 | 209 | 10 | 5 | 19,265 | 19,242 |
| Stage BL | 26 | 24 | 2 | 0 | 7,543 | 7,541 |

Stage CJ's 19,242 unique anchor keys exactly equal the frozen aggregate's
19,242. Stage BL's 7,541 unique keys exactly equal its aggregate's 7,541. There
are no key-only rows, no unpaired anchor rows, and no lost transaction identities.

The remaining review fields are:

- 10 Stage CJ `outcomeIndex` backfills (`999 -> 0/1` across nine trade hashes;
  one hash appears twice);
- 3 metadata-enrichment rows (`slug`/`title`/`eventSlug`);
- 2 MERGE `outcome` drifts (`Yes -> ""`), one in Stage CJ and one in Stage BL.

Raw byte-difference counts are recorded explicitly: Stage CJ 35 new-only / 12
aggregate-only raw rows; Stage BL 3 new-only / 2 aggregate-only raw rows. These
differences come from window-boundary duplication and the field drift above;
they are not silently collapsed into byte identity.

## What changed

- Added a schema-v6 cursor fetcher that refuses bare lists and fabricated empty
  confirmations.
- Added deterministic Stage CJ/BL window revalidation.
- Added semantic union comparison with anchor-key and raw-row counters.
- Added the H-088 summary builder and source-binding audit.
- Added H-082 preflight support for a semantic-but-not-byte-clean prior anchor.
- Added a hash-bound H-073 resume shim after the observer was accidentally
  stopped by SIGTERM; the original `observer.py` remains unchanged.

## Verification

- H-088 focused suite: **87 passed**.
- H-073 observer/resume suite: **12 passed**.
- Full project suite: **3,263 passed / 5 skipped** in **172.14 s**.
- Peak RSS: **1,754,562,560 bytes**; swaps: **0**.
- Independent H-088 audit: **41/41 checks passed**.
- H-082 metadata-only preflight on the still-open H-073 artifact: **11/14**,
  `ready: false`, with exactly the three pre-close coverage/terminal-proof
  failures. This is expected and does not authorize the evaluator.

## Boundaries

H-088 is a data-integrity audit. It does not inspect forward behavior, PnL,
settlement, strategy economics or final inventory. The original frozen Stage CJ
ACTIVITY_ALL hash remains mandatory in the H-082 input path. See `RUNBOOK.md`.

`PREREG.json` is a retrospective execution-identity record, not a pre-run
preregistration.
