# H-088 Runbook — Post-Close H-082 Input Path

**Do not run the one-use H-082/T-137 evaluator from this artifact.**

H-088 is a completed data-integrity audit of the Stage CJ and Stage BL prior
anchors.  The forward sample remains in Stage DK / H-073 and is not evaluator
ready before its frozen close at `2026-11-18T20:00:00Z`.

## 1. Verify H-088

From the H-088 artifact directory:

```bash
shasum -a 256 -c SHA256SUMS
python3 audit_h088.py
```

Require `all_pass: true`.  If any hash, source binding, journal count or
preflight expectation fails, preserve the artifact and treat the H-082 path as
`DATA_INCOMPLETE`.

## 2. Close and snapshot H-073

Follow the Stage DO post-close runbook.  Confirm the observer process has exited,
snapshot `ACTIVITY_WINDOWS.jsonl`, and run the fixed H-084 revalidation harness
for every selected legacy window.

Do not use `empty_confirmed` schema-v5 receipts as independent terminal proof.

## 3. Preflight H-082 inputs with H-088

After the revalidated H-073 artifact exists, include both H-088 arguments:

```bash
python3 scripts/preflight_h082_inputs.py \
  --artifact "$H073_REVALIDATED" \
  --prior-activity "$STAGE_CJ/ACTIVITY_ALL.jsonl" \
  --prereg "$H082_PREREG" \
  --start-ts 1794772800 --end-ts 1795032000 \
  --lookback-start-ts 1794495900 \
  --conversions "$RUN/conversions.json" \
  --prior-anchor-audit "$H088/H088_ANCHOR_AUDIT.json" \
  --prior-anchor-audit-dir "$H088" \
  --output "$RUN/H082_INPUT_PREFLIGHT.json"
```

Require:

- `ready: true`;
- all checks pass;
- `stage_cj_prior_hash_match` passes against the frozen
  `cb88359be81dd7da6d5b309bd9397c90288ceedc25fc912f5e3d61dc9b658a16`;
- `stage_cj_prior_anchor_audit` passes with
  `SEMANTIC_MATCH_WITH_REVIEW_FIELDS`;
- `stage_cj_prior_anchor_source_binding` passes;
- `reads_activity_rows: false`.

The current pre-close H-073 snapshot is **11/14** with exactly three expected
failures: `forward_coverage_complete`,
`forward_terminal_proof_complete`, and
`lookback_terminal_proof_complete`.  Do not treat those pre-close failures as a
final verdict.

## 4. One-use evaluator gate

Only after the Stage DO runbook and step 3 pass may `target_h073_forward_evaluator.py`
run exactly once.  Record the result even if it is `DATA_INCOMPLETE`; do not
retune, rerun or inspect the result before the preflight.

## 5. Residual review boundary

The two MERGE `outcome` drifts and ten Stage CJ `outcomeIndex` backfills remain
explicit review fields.  They are not byte identity, and they do not prove that
the old and new public API rows have identical downstream semantics.  Any future
code that consumes `outcome` or `outcomeIndex` must cite the field-level diff.
