# H-082 — Frozen H-073 Forward Behavior Evaluation

**Status:** frozen before any H-073 forward outcome inspection  
**Production:** NO-GO  
**Live orders / signatures / credential reads:** 0 / 0 / none

## Question

Does the target's publicly observed forward behavior reproduce the previously
measured action-level structure without using forward outcomes for tuning:

1. exact final `k`, first-30-minute set and later additions;
2. first-leg observed side, row size, same-timestamp size and timing;
3. adjacent-highest range expansion conditional on observed timestamps;
4. clean pre-REDEEM residual inventory path and final net side.

This evaluator is P&L-free. It does not read settlement winners, fees,
slippage, fills of a hypothetical copy strategy, or account-side order state.

## Frozen sample

- Target: `0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D`
- H-073 artifact:
  `artifacts/stage_dk_h073_post_stage_cj_forward_observer_20261115T1941Z`
- Prior-history lookback start: `2026-11-12T15:05:00Z` (`1794495900`)
- Forward analysis start: `2026-11-15T20:00:00Z` (`1794772800`)
- Frozen forward end: `2026-11-18T20:00:00Z` (`1795032000`)
- Evaluation is one use after the observer reaches the frozen end and its
  process exits.

## Cohort

A weather event enters the clean-lookback cohort only if:

- its first target BUY is in the forward window;
- its Gamma event has a finite end at or before the frozen forward end;
- the event has no prior inventory-changing target activity in the combined
  Stage CJ plus H-073 boot lookback;
- none of the final directly bought conditions had prior target
  inventory-changing activity in that lookback.

Lookback cleanliness is `LOOKBACK_CLEAN_NOT_WALLET_ATTESTED`. It is not a
wallet balance snapshot.

## Exact definitions

- Final BUY set: distinct conditions with a target BUY fill before Gamma event
  end and inside the frozen forward window.
- First-30-minute set: conditions whose first target BUY is at most 1,800
  seconds after the event's first target BUY.
- First-timestamp baseline: conditions whose first target BUY shares the first
  target BUY timestamp.
- Constant-`k=4` baseline: top four contiguous ladder conditions by YES mid
  from the latest complete book snapshot received at or before the first BUY.
  Maximum book age is 1,800 seconds. Missing/stale books are not synthesized.
- Final contiguity: all directly bought conditions must occupy one contiguous
  interval in Gamma `groupItemThreshold` order.
- First-leg side is descriptive only and remains `DATA_BLOCKED` as a causal
  choice.
- Expansion step: only a single newly observed condition at one timestamp is
  scored. The candidate set is conditions adjacent to the already selected
  interval; the prediction is the highest latest available YES mid, with lower
  ladder index breaking ties. Multi-condition timestamp batches are recorded
  but unscored.
- Residual inventory path:
  - BUY/SELL update the observed outcome bucket;
  - MERGE removes `size` YES and NO shares from the condition;
  - CONVERSION uses decoded on-chain `bits` and `amount`, burns NO on selected
    indices and adds YES on unselected indices;
  - REDEEM is a terminal boundary. The first REDEEM second and later rows are
    excluded. Any same-second non-REDEEM row or post-REDEEM endogenous action
    makes the boundary `DATA_INCOMPLETE`.
  - Missing decoded conversion transactions make the inventory path
    `DATA_INCOMPLETE`.

## Inherited gates

Exact-k / first-30-minute path (project Stage A draft gates):

- at least 30 clean events;
- first-30-minute exact-set rate at least 50%;
- mean IoU at least 0.75;
- mean target coverage at least 0.85;
- first-30-minute `k` accuracy at least 50%.

First leg (project Stage B draft gates):

- at least 30 clean events;
- median first-row size in 3–7 shares;
- median timing in 29–45 hours before event end;
- at least 70% of first legs in 24–48 hours.

Expansion order (H-013 gate):

- at least 100 scorable single-condition transitions;
- accuracy at least 50%;
- accuracy above the uniform random adjacent baseline.

Residual inventory (H-071/H-021 sensitivity prediction, not a PnL gate):

- at least 20 clean, complete pre-REDEEM event inventories;
- at least 95% have final net side YES.

If any required sample-size gate is not reached, that component is
`DATA_INCOMPLETE`, not a failure and not a pass.

## Decision

- All four behavioral components pass and all activity/lookback receipts are
  complete: `BEHAVIOR_GATES_PASSED_PARTIAL_SIDE_QUEUE_BLOCKED`.
- Any component fails: `BEHAVIOR_GATES_NOT_MET`.
- Receipt gap, Stage CJ hash mismatch, missing event coverage, missing
  conversion or dirty REDEEM boundary: `DATA_INCOMPLETE` where it affects the
  component.
- Side choice, maker placement, cancel/replace and queue priority remain
  `DATA_BLOCKED` regardless of result.
- No result from this evaluator can promote production without a separate
  execution and untouched economics confirmation.

## One-shot rule

The forward sample is not used to change features, thresholds, book age,
cohort rules or code. The evaluator runs once after close. Any infrastructure
failure is preserved as a separate attempt; tuning on the forward sample is
prohibited.

## Commands

Conversion decoding:

```bash
python3 scripts/target_conversions.py \
  --activity "$STAGE_CJ/ACTIVITY_ALL.jsonl" \
  --activity "$ARTIFACT/raw/activity/*.jsonl" \
  --from-ts 1794772800 --to-ts 1795032000 \
  --json "$RUN/conversions.json" \
  --raw-output "$RUN/conversion_tx_inputs.jsonl"
```

Behavior evaluation:

```bash
python3 scripts/target_h073_forward_evaluator.py \
  --artifact "$ARTIFACT" \
  --prior-activity "$STAGE_CJ/ACTIVITY_ALL.jsonl" \
  --conversions "$RUN/conversions.json" \
  --output "$RUN/evaluation" \
  --start-ts 1794772800 \
  --end-ts 1795032000 \
  --lookback-start-ts 1794495900 \
  --max-book-age-seconds 1800 \
  --first-window-seconds 1800
```
