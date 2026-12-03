# Stage A Result — Target k Model

- **Status:** `EXPLORATORY_NOT_PREREGISTERED`
- **Verdict:** **`BEHAVIORAL_SELECTION_NOT_REPLICATED`**
- **PnL:** none
- **Production:** NO-GO

## Question

Can a causal model predict the target's selected-range size `k` well enough to
reproduce the target's bucket set from decision-time market features?

## Data split

| split | dates | events | target k distribution |
|---|---|---:|---|
| training | 2026-10-14..18 | 45 | 3:2, 4:13, 5:13, 6:9, 7:6, 8:2 |
| validation | 2026-10-19..21 | 37 | 3:1, 4:8, 5:13, 6:10, 7:4, 11:1 |
| behavioral holdout | 2026-10-22..23 | 15 | 3:1, 4:3, 5:11 |

The behavioral holdout is small and dominated by `k=5`; it is not a PnL
holdout.

## Model selection

Models compared with 5-fold GroupKFold by date on the training split:

- dummy;
- decision tree depth 3/4;
- random forest classifier;
- multinomial logistic regression;
- random forest regressor;
- ridge regression;
- k-nearest-neighbor regressor.

Selection rule: highest training-CV range exact match, then mean IoU, then
name. The selected model was **`rf_reg`**.

## Training CV

| model | range exact | mean IoU | target overlap | k accuracy |
|---|---:|---:|---:|---:|
| rf_reg | **42.9%** | 0.849 | 92.0% | 42.2% |
| rf_cls | 40.0% | 0.869 | 93.7% | 46.7% |
| ridge | 40.0% | 0.823 | 91.0% | 40.0% |
| logit | 28.6% | 0.792 | 83.7% | 26.7% |
| tree4bal | 25.0% | 0.776 | 83.6% | 37.8% |
| tree3bal | 21.7% | 0.770 | 85.5% | 31.1% |
| knn_reg | 18.2% | 0.770 | 89.1% | 33.3% |
| dummy | 3.8% | 0.712 | 81.2% | 11.1% |

## Validation

| policy | range exact | mean IoU | target overlap | k accuracy | k MAE |
|---|---:|---:|---:|---:|---:|
| rf_reg | **18.2%** | 0.792 | 87.2% | 40.5% | 0.757 |
| constant k=5 | **17.4%** | 0.798 | 89.9% | 35.1% | 0.919 |
| oracle k | **63.6%** | 0.877 | 92.6% | 100% | 0.000 |

The learned model did **not** beat the constant-k=5 baseline on validation.
The oracle-k baseline remains much stronger, confirming that the top-k window
rule is useful only if `k` is known.

## Behavioral holdout

| policy | range exact | mean IoU | target overlap | k accuracy |
|---|---:|---:|---:|---:|
| rf_reg | 41.7% | 0.846 | 92.9% | 66.7% |
| constant k=5 | **58.3%** | 0.878 | 96.7% | 73.3% |
| oracle k | **75.0%** | 0.911 | 94.6% | 100% |

The holdout is dominated by `k=5`, so the constant baseline looks strong there.
This is not evidence that the learned model generalizes.

## Interpretation

1. Market concentration features are directionally related to `k`, but the
   relationship is not stable enough across dates.
2. The CV-selected model collapses on validation and does not beat a constant
   `k=5`.
3. The target's `k` is either:
   - driven by features not present in this dataset (weather uncertainty,
     spread/depth, city/time, private information), or
   - stochastic/state-dependent in a way this feature set cannot identify.
4. A full target-replication PnL backtest would be premature.

## Decision

- Do **not** run Stage B–E from this model.
- Do **not** lower the exact-match gate after seeing validation.
- Do **not** treat the behavioral holdout as independent PnL evidence.
- Keep production **NO-GO**.

## Next valid work

1. Extend decision-time features with spread, displayed depth, and weather
   uncertainty.
2. Extend the behavioral sample to 10/24–25 if event metadata can be recovered.
3. Consider a pre-registered coverage-oriented policy (e.g., a superset range)
   instead of exact `k`; this is a new hypothesis, not a gate relaxation.
4. Only after a new behavioral model passes its frozen gate, proceed to
   completion/conversion and execution replication.

Artifacts:

- `stage_a_k_model/result.json`
- `stage_a_k_model/README.md`
- `scripts/target_k_model.py`
- `scripts/test_target_k_model.py`

---

## Post-Stage-A root-cause addendum

The exact static-range hypothesis is now closed as a first-gate design. See
`STAGE_A_ROOT_CAUSE.md` for the full diagnosis.

Key reasons:

1. **The top-k window rule is not exact even with oracle `k`.** Validation
   oracle-`k` exact match is only 63.6%.
2. **The final selected set is not a single-time decision label.** It is the
   union of target BUY fills, later completion, conversion-created inventory,
   and merge/inventory operations. The earliest BUY is only a proxy for the
   start of the action sequence.
3. **More market features did not close the gap.** Weather dispersion and
   displayed depth have directional information, but adding them did not make
   validation exact match pass. Recent public flow had near-zero correlation
   with `k`.
4. **The larger 10/24–26 sample reproduces the structural result.** It has 177
   events / 800 conditions; at >=50% book coverage, top-k with oracle `k` is
   63.2% exact and fixed top-5 is 17.5% exact. See
   `BEHAVIOR_SAMPLE_2026-10-24_26.md`.

### Decision after the addendum

- Keep the exact static-range gate **failed and closed**.
- Do not run Stage B–E or PnL from the Stage A model.
- Do not call a coverage-oriented window an exact replication.
- The next valid experiment is an **action-level behavioral replay**:
  first-leg side/size/timing, then completion/conversion/merge state
  transitions, then inventory-path fidelity.
- The first-leg evidence is strong enough to justify building that replay, but
  not strong enough to justify PnL by itself.

### New behavioral evidence

The extended sample gives 800 target conditions with valid end times:

- observed-price side mapping: **94.4%** (non-causal);
- causal pre-trade YES-mid side accuracy: **50.9%** on 639 covered rows;
- median first size: **5 shares**;
- p90 first size: **8 shares**;
- median entry time: **37.7h** before resolution;
- first legs in the 24–48h window: **75.6%**.

This is a Stage B input for size/timing only. The side gate is not passed; the
observed-price mapping is a price-side consistency identity, not a causal rule.
