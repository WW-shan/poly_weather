# Probability-Side Event Pair Research

- **Status:** research-only; **no viable candidate**.
- **Production decision:** **NO-GO**.
- **Sample:** 2026-10-26 through 2026-10-30, highest-temperature city-date events.
- **Strategy family:** event-level contiguous range + state-dependent first leg + pair-cost completion + merge + residual settlement.
- **Not a price-band study:** the range is selected from the event ladder and the first leg is chosen from a causal state rule.

## Why this experiment exists

The prior research showed that static NO bands and calendar-window P&L are not a stable strategy. This experiment tests the target-like mechanism directly:

1. select a contiguous five-bucket range with the largest sum of decision-time YES mids;
2. take one side first;
3. complete the opposite side only when the executable pair cost is below one;
4. merge matched shares immediately;
5. hold residual inventory to settlement.

Three protocol versions were run. The first exposed a state-machine bug, so its result is preserved but is **not valid evidence**.

## Results

| version | state machine | net P&L | 0.5c fee | all-unresolved-loss | top-5 share | verdict |
|---|---|---:|---:|---:|---:|---|
| v1 | buggy: opposite fills after merge | **+$22.14** | +$7.88 | -$35.05 | 164.0% | INCONCLUSIVE / invalid |
| v2 | cycle reset, max 5 cycles | **+$12.31** | -$27.65 | -$22.62 | 276.2% | INCONCLUSIVE |
| v3 | v2 + fair-value veto | **+$7.04** | -$14.99 | -$27.31 | 596.4% | INCONCLUSIVE |

All three fail at least one robustness gate. v2 and v3 fail 0.5c fee stress, unresolved-loss bound, event-bootstrap CI, and concentration. v3 also has only one positive date.

## What the data says

- Pair lock is real but thin: v2 merge lock **+$63.08** on **$3,027.20** buy cost.
- Residual P&L is negative: v2 **-$50.77**; pairing is carrying the result.
- The unresolved book is mostly cheap YES: v2 **862.43 YES / 0 NO shares**; v3 **430.41 YES / 40 NO**.
- The all-win unresolved bound is large but misleading: v2 **+$839.80** versus all-loss **-$22.62**.
- The best simple control is **all-YES-first**: v2 +$26.77, v3 +$28.74. The probability-side and fair-value policies do not beat it.
- The fair-value veto is not a fix. It shifts the book toward NO and extreme edges; the model is overconfident there.

## v1 state-machine bug

After a full merge, v1 did not reset `first_side`. A later opposite-side print could therefore create a new residual position without a new first leg. This inflated/contaminated the result. v2 resets the state after a full merge and requires a new first leg for each cycle. The regression test is:

`test_simulate_event_cycle_reset_requires_new_first_leg_after_merge`

## Frozen data

- v2 frozen sample: `frozen/`
- v3 frozen sample with point-in-time `pyes_ledger`: `frozen_v3/`
- causal catalog: 238 events / 2,320 conditions
- settlement cache subset: 914 conditions
- v3 point-in-time model rows: 336,382

Large frozen tapes and result JSONs are local-only. Their byte counts and SHA-256 values are in `ARCHIVE_MANIFEST.tsv`; the compact machine summary is `SUMMARY.json` and the independent consistency checks are in `VERIFY.json`.

## 2026-10-31 confirmation check

The next date is **data-blocked**:

- 47 causal events
- 37 eligible events
- 185 selected conditions
- only 64 resolved (34.6%)
- 0 events with full selected settlement

It cannot be used as a confirmation sample yet.

## Reproduction

```bash
# v2
PYTHONDONTWRITEBYTECODE=1 python3 scripts/probability_side_pair_backtest.py \
  --prereg data/research/probability_side_pair_2026-10-26_30/PREREG_V2.json \
  --frozen-dir data/research/probability_side_pair_2026-10-26_30/frozen \
  --output data/research/probability_side_pair_2026-10-26_30/result_v2.json \
  --markdown data/research/probability_side_pair_2026-10-26_30/RESULT_V2.md

# v3
PYTHONDONTWRITEBYTECODE=1 python3 scripts/probability_side_pair_backtest.py \
  --prereg data/research/probability_side_pair_2026-10-26_30/PREREG_V3.json \
  --frozen-dir data/research/probability_side_pair_2026-10-26_30/frozen_v3 \
  --output data/research/probability_side_pair_2026-10-26_30/result_v3.json \
  --markdown data/research/probability_side_pair_2026-10-26_30/RESULT_V3.md
```


## Markout and maker rebate

Using the frozen book tape and `scripts/adverse_selection.py`:

| version | first-leg +10m mean | first-leg +1h mean | first-leg +10m median |
|---|---:|---:|---:|
| v2 | +0.131c | +0.006c | +0.400c |
| v3 | +0.163c | +0.245c | +0.400c |

The sample does **not** show immediate adverse selection: mean markout is positive
at both horizons, and the median is +0.4c. However, the strategy's entire gross
edge is only **0.150c/share** (v2) and **0.118c/share** (v3), almost exactly the
size of the observed +10m markout. Any queue loss or execution haircut can erase it.

Maker rebates help but do not fix the tail:

- target-derived maker rebate: roughly **30bp of buy notional**;
- v2 +30bp: net +$21.39, all-unresolved-loss **-$13.54**;
- v3 +30bp: net +$15.01, all-unresolved-loss **-$19.33**.

The strategy remains concentrated and unresolved-loss-negative even after rebates.


### All-YES control stress

The strongest simple control was all-YES-first on the fair-value-filtered
conditions:

| metric | value |
|---|---:|
| fills | 1,575 |
| buy cost | $2,486.13 |
| net P&L | **+$28.74** |
| all-unresolved-loss | **+$3.53** |
| unit edge | +0.456c/share |
| event-bootstrap 95% CI | [-$19.00, +$75.78] |
| top-5 event share | **68.2%** |
| 0.5c fee stress | **-$3.10** |
| 50% fill stress | +$20.24 |
| 50% fill all-loss | -$4.41 |

Even the best control fails the 0.5c fee gate, the event-bootstrap gate, and the
top-5 concentration gate. At a 30bp maker rebate it reaches +$36.20 and
all-loss +$10.98, but top-5 remains about 54% and the CI still crosses zero.
This is not a viable candidate.

## Decision

Do **not** promote this family to paper or live. Do not tune bands, cycle caps, or fair-edge thresholds on the same 10/26-30 sample. The next useful step is a new settlement-complete sample plus conversion-aware residual data and queue/adverse-selection evidence.

## External search

Fresh arXiv search addendum: `data/research/target_logic_2026-11-01/literature/SEARCH_ADDENDUM_2026-11-01.md`.
