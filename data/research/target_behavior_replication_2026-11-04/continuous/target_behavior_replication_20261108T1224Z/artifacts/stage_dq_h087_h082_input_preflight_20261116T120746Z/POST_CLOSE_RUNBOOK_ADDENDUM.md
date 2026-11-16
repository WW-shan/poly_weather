# Addendum to the H-073 post-close runbook

Use this addendum **after** `conversions.json` is produced and **before** the
one-use H-082/T-137 evaluator.

```bash
python3 scripts/preflight_h082_inputs.py \
  --artifact "$RUN/revalidated_artifact" \
  --prior-activity "$STAGE_CJ/ACTIVITY_ALL.jsonl" \
  --prereg "$PREREG" \
  --start-ts 1794772800 --end-ts 1795032000 \
  --lookback-start-ts 1794495900 \
  --conversions "$RUN/conversions.json" \
  --output "$RUN/H082_INPUT_PREFLIGHT.json" \
  | tee "$RUN/H082_INPUT_PREFLIGHT.stdout.json"
```

Require `ready: true`. This metadata-only preflight verifies:

- forward and lookback coverage;
- every window's `data_sha256`;
- terminal-proof kind (v5 `empty_confirmed` is rejected);
- Stage CJ prior hash;
- universe page hashes;
- book snapshot/attempt presence;
- conversions file presence;
- H-082 Amendment-2 code freeze.

If `ready` is false, record `DATA_INCOMPLETE` and **do not run the evaluator**.
The preflight does not parse activity rows or evaluate PnL/outcomes.
