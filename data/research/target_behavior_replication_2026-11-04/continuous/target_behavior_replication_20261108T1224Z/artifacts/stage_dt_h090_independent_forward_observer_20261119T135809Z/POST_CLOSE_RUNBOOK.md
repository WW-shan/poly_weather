# H-090 post-close runbook

This runbook is intentionally manual and fail-closed. Do not run the evaluator
from a partial sample or from a stopped/dirty observer.

## Preconditions

- The observer has written `TERMINAL.json` with `status: COMPLETE`.
- `OBSERVER.lock` is released (the observer process is gone).
- `EVALUATOR_CLAIM.json` and `EVALUATOR_DONE.json` do not exist.
- `EVALUATOR_CODE_PREFLIGHT.json` still has `all_match: true`.
- The forward window has reached `2026-11-22T20:00:00Z`.
- The work directory is outside the source artifact.

## Command

```sh
H090="$PWD/data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_dt_h090_independent_forward_observer_20261119T135809Z"
WORK="$PWD/data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_du_h090_closeout_20261122T200500Z"
STAGE_CJ="$PWD/data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_cj_h041_h021_forward_inventory_20261115T1825Z"
H088="$PWD/data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_dr_h088_stage_cj_legacy_revalidation_20261116T122650Z"

python3 "$H090/post_close.py" \
  --artifact "$H090" \
  --work-dir "$WORK" \
  --stage-cj "$STAGE_CJ" \
  --h088 "$H088" \
  --evaluator-prereg "$H090/EVALUATOR_PREREG.json" \
  --lookback-start-ts 1794495900 \
  --start-ts 1795118400 \
  --max-end-ts 1795377600
```

The sequence is:

1. two complete activity refetch passes, 300 seconds apart, identical union hash;
2. derived settled artifact built from pass 2 only;
3. transactional book freeze on that derived artifact, with zero excluded rows/attempts;
4. conversion decoder into `conversions.json`;
5. H-082 input preflight with the H-088 anchor audit and exact 14/14 checks;
6. exclusive `EVALUATOR_CLAIM.json`, then exactly one evaluator invocation.

Any nonzero command or invalid gate writes `POST_CLOSE_STATUS.json` in `WORK`
and stops before the next step. A claim is never created before the 14/14
preflight. A claimed but failed evaluator is not retried.

The evaluator output is `WORK/evaluator/result.json`; its SHA-256 manifest is
written by the frozen evaluator. The closeout status records `evaluator_runs`.
