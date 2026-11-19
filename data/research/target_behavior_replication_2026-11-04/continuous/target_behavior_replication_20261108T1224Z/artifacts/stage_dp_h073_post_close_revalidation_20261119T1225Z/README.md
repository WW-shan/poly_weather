# Stage DP — post-close H-073 legacy-window revalidation

**Status:** `DATA_INCOMPLETE`
**Production:** NO-GO
**H-082/T-137 evaluator runs:** 0

All **358** selected legacy windows were re-fetched with the schema-v6 terminal
proof. **340** matched exactly; **18** did not (11 SHA-only and 7 SHA plus row
count). The source `ACTIVITY_WINDOWS.jsonl` hash stayed
`5d6ebf17d162dc45e627c903125fa28a3affb502ed25439ef83c39685f75cc0f` through the
run, and the harness refused to build `revalidated_artifact/`.

Row-level audit found 51 added core-row occurrences and zero removals. Forty-five
added core keys are absent from the original union; six are boundary rows that
appear elsewhere. Fifteen rows differ only in metadata fields.

The one-use evaluator was not run. See
`../stage_ds_h089_h073_post_close_audit_20261119T123738Z/` for the independent
audit and `revalidation/REVALIDATION_SUMMARY.json` for the exact status counts.
