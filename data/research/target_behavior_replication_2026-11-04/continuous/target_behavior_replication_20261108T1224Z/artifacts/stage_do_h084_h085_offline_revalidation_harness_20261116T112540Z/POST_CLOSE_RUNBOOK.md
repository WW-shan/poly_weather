# Post-close runbook — H-073 legacy revalidation and H-082 one-use evaluator

**Run only after the observer process exits at or after `2026-11-18T20:00:00Z`.
Do not start the evaluator before every legacy window matches.**

Set:

```bash
H073="$PWD/data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_dk_h073_post_stage_cj_forward_observer_20261115T1941Z"
STAGE_CJ="$PWD/data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_cj_h041_h021_forward_inventory_20261115T1825Z"
PREREG="$PWD/data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_dl_h082_h073_forward_evaluator_amendment_2_20261116T103533Z/PREREG_AMENDMENT_2.json"
RUN="$PWD/data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_dp_h073_post_close_revalidation_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$RUN"
```

## 1. Verify the observer is closed and the artifact is stable

```bash
ps -p 80905 -o pid,etime,command || true
cat "$H073/OBSERVER_STATE.json" | jq '{status,stopped_utc,stop_reason,last_activity_end_utc,activity_complete_windows,activity_failed_windows}'
shasum -a 256 "$H073/ACTIVITY_WINDOWS.jsonl" | tee "$RUN/source_activity_windows.sha256"
```

The process must be gone and `OBSERVER_STATE.json` must be terminal. If the
process is still alive, stop here.

## 2. Freeze the legacy selection (metadata only)

```bash
python3 scripts/revalidate_h073_windows.py \
  --artifact "$H073" \
  --work-dir "$RUN/revalidation" \
  --dry-run | tee "$RUN/SELECTION.json"
```

This writes `LEGACY_SELECTION.json` with the exact 358-or-later key list, source
hash and per-window archived hashes. Do not edit it.

## 3. Re-fetch and compare every legacy window

```bash
python3 scripts/revalidate_h073_windows.py \
  --artifact "$H073" \
  --work-dir "$RUN/revalidation" \
  --build-artifact "$RUN/revalidated_artifact" \
  | tee "$RUN/REVALIDATION.stdout.json"
```

Resume after an interruption with `--resume`; retry transient fetch failures with
`--resume --retry-errors`. The builder is fail-closed: it will not create
`revalidated_artifact` unless every selected window has exact `data_sha256` and
row-count equality.

Check:

```bash
jq '{all_match,revalidated_artifact_ready,legacy_windows,matched_windows,status_counts,source_stable}' \
  "$RUN/revalidation/REVALIDATION_SUMMARY.json"
```

If `all_match` is false: record `DATA_INCOMPLETE`, preserve the journal, and
**do not run the H-082 evaluator**. The one-use forward sample must not be
consumed with an invalid artifact.

## 4. Preflight the frozen H-082 code hashes

```bash
python3 scripts/preflight_h082_freeze.py --prereg "$PREREG" --repo-root . \
  | tee "$RUN/H082_PREFLIGHT.json"
```

Require `all_match: true`. If false, stop; do not run the evaluator.

## 5. Decode conversions from the revalidated activity

```bash
python3 scripts/target_conversions.py \
  --activity "$STAGE_CJ/ACTIVITY_ALL.jsonl" \
  --activity "$RUN/revalidated_artifact/raw/activity/*.jsonl" \
  --from-ts 1794772800 --to-ts 1795032000 \
  --json "$RUN/conversions.json" \
  --raw-output "$RUN/conversion_tx_inputs.jsonl" \
  | tee "$RUN/CONVERSION_DECODE.log"
```

Require a complete decode: every selected CONVERSION transaction must have a
row, and `CONVERSIONS.jsonl`/`conversions.json` must be non-empty if any
CONVERSION rows exist in the forward window.

## 5b. Preflight evaluator inputs

After `conversions.json` exists, run the metadata-only input preflight:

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

Require `ready: true`. If false, record `DATA_INCOMPLETE` and do not run the
evaluator.

## 6. Run the frozen evaluator exactly once

```bash
python3 scripts/target_h073_forward_evaluator.py \
  --artifact "$RUN/revalidated_artifact" \
  --prior-activity "$STAGE_CJ/ACTIVITY_ALL.jsonl" \
  --conversions "$RUN/conversions.json" \
  --output "$RUN/evaluation" \
  --start-ts 1794772800 --end-ts 1795032000 \
  --lookback-start-ts 1794495900 \
  --max-book-age-seconds 1800 --first-window-seconds 1800 \
  --evaluator-prereg "$PREREG" \
  | tee "$RUN/EVALUATION.stdout.json"
```

Record the result even if `sample_status` is `DATA_INCOMPLETE` or
`behavior_verdict` is `BEHAVIOR_GATES_NOT_MET`. Do not change thresholds,
features, book age, cohort, code or data after seeing the result. Do not rerun.

## 7. Close the record

- Preserve `REVALIDATION.jsonl`, `REVALIDATION_SUMMARY.json`,
  `revalidated_artifact/`, `conversions.json`, `conversion_tx_inputs.jsonl`,
  `evaluation/result.json`, `evaluation/README.md`, and all logs.
- Append a ledger event with the exact result and the evaluator run count.
- Keep the original H-073 artifact and all pre-fix windows untouched.
- Production remains **NO-GO**.
