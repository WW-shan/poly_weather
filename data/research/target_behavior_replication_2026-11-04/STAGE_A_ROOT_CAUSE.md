# Stage A Root-Cause Diagnosis

- **Status:** post-hoc diagnosis of an exploratory failure; no PnL.
- **Verdict:** **`EXACT_STATIC_RANGE_REPLICATION_NOT_SUPPORTED`**.
- **Production:** NO-GO.
- **Decision:** do not run Stage B–E or any PnL backtest from the Stage A model.

## Question

Why did the causal `k` model fail to reproduce the target's selected bucket set,
even though the target's observed set is almost always contiguous and almost
always contains the maximum YES mid?

## Evidence

### 1. The failure is not only `k`

Stage A validation (2026-10-19..21, 37 events, 22 evaluable range events):

| policy | k accuracy | range exact | mean IoU | target coverage |
|---|---:|---:|---:|---:|
| selected `rf_reg` | 40.5% | 18.2% | 0.792 | 87.2% |
| constant `k=5` | 35.1% | 17.4% | 0.798 | 89.9% |
| oracle `k` | 100.0% | **63.6%** | 0.877 | 92.6% |

Even with the target's own `k`, the top-k-by-mid rule is only 63.6% exact.
The Stage A design therefore has two independent error sources:

1. `k` is not reliably predictable from the supplied features;
2. the top-k-sum window is not the target's exact window rule.

The target's selected set contains the maximum YES mid in **97/97** events in
the 50%-coverage sample. A center-anchored window with oracle `k` is also about
60% exact, not 100%. The target's range is centered-ish, but its exact left and
right boundaries are not recovered by a single market-concentration formula.

### 2. The larger 10/24–26 sample shows the same structural result

The new P&L-free sample contains 177 events and 800 observed target BUY
conditions. At >=50% decision-time book coverage it yields 82 events:

| metric | value |
|---|---:|
| target set contiguous | 87.8% |
| top-k by YES mid with oracle `k`: exact | **63.2%** |
| top-k by YES mid with oracle `k`: IoU | 0.833 |
| top-k by YES mid with oracle `k`: target coverage | 88.3% |
| fixed top-5: exact | 17.5% |
| fixed top-5: target coverage | 92.7% |
| target `k` range | 2–9 |

The exact-match rate by target size is informative:

| target k | events | top-k exact |
|---:|---:|---:|
| 2 | 7 | 42.9% |
| 3 | 16 | 68.8% |
| 4 | 23 | 81.8% |
| 5 | 23 | 64.7% |
| 6 | 8 | 0.0% |
| 7 | 3 | 0.0% |

The top-k rule works reasonably for small ranges and breaks down for larger
ranges. This is consistent with a state-dependent process rather than a fixed
range-size rule.

### 3. More market features do not close the gap

Exploratory feature checks on the 10/14–22 sample:

- previous-day weather-ensemble dispersion vs target `k`: correlation about
  **+0.39**;
- forecast 95%-mass window size vs target `k`: correlation about **+0.42**;
- public recent-flow features vs target `k`: absolute correlations below
  **0.04**;
- top-k by displayed depth: **18.6%** exact;
- top-k by mid×depth: **47.5%** exact;
- top-k by mid: **69.5%** exact.

Weather uncertainty is a real direction of association, but adding those
features to the exploratory `k` model did not improve validation exact match.
Displayed depth and recent public flow are not the missing selection signal in
this sample.

### 4. The final selected set is not a clean static decision label

The target's observed selected set is the union of conditions with at least one
target BUY. That set is produced over time by:

- first-leg acquisition;
- direct opposite BUY completion;
- conversion-created inventory;
- merge/capital recycling;
- possible residual inventory management.

The earliest target BUY is only a proxy for the first decision. It is not the
moment at which the final set was chosen. A model that predicts the final set
at that proxy timestamp is therefore solving a harder and partly ill-posed
problem: it must infer later fills and inventory operations from an earlier
market snapshot.

This is the main conceptual error in Stage A. It is not repaired by adding one
more `k` feature or lowering the exact-match gate.

## Decision

- Keep the Stage A exact-set gate **closed**.
- Do not run any Stage B–E or PnL experiment from the Stage A model.
- Do not relabel a coverage-oriented window as an exact replication.
- Do not use the 10/24–26 sample as an independent PnL holdout; 102/177 events
  use a reconstructed full ladder, and 10/24–26 overlaps earlier economic
  research.

## Next valid behavioral target

The next experiment should model the target's **action sequence**, not only its
final set:

1. at each target action timestamp, observe causal inventory and market state;
2. treat BUY YES/NO as an observed fill outcome, not a freely chosen side label;
3. predict quote/fill behavior, condition, and size;
4. replay the resulting inventory path;
5. compare action-level fidelity and inventory-path similarity to the target;
6. only after those gates pass, run a separate execution and PnL stage.

This is a different behavioral hypothesis, not a relaxation of the failed
static-range gate. The first-leg evidence supports a Stage B replay for **size
and timing**, but not for side:

- observed-price side mapping: **94.4%** (non-causal; the price contains the side);
- causal pre-trade YES-mid side accuracy: **50.9%** on 639 covered rows;
- median first size: **5 shares** (p90 8);
- median entry time: **37.7h** before resolution;
- **75.6%** of first legs enter 24–48h before resolution.

The Stage B side gate is **DATA_BLOCKED**, not merely “not passed.” The public
tape has fills but no order submissions, cancel/replace events, or queue
position, so it cannot separate a side decision from a two-sided quote whose
first fill happened to be YES or NO. Replace the old side gate with a
quote/fill-process gate. These numbers do not prove P&L. See
`SIDE_IS_FILL_DETERMINED.md`.

## Artifacts

- `behavior_sample_2026-10-24_26/`
- `behavior_sample_2026-10-24_26/selection_match_coverage50/`
- `STAGE_A_RESULT.md`
- `scripts/target_behavior_sample.py`
- `scripts/test_target_behavior_sample.py`
