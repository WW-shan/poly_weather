# Target Bucket-Selection Match

- **Status:** descriptive behavioral analysis; no PnL.
- **Script:** `scripts/target_selection_match.py`
- **Tests:** `scripts/test_target_selection_match.py` (13 passed at time of run)
- **Result:** `selection_match/` and `selection_match_coverage50/`

## Question

At the target's first observed BUY time, does the target's chosen bucket set
look like a causal market-implied contiguous range?

## Method

For each target city-date event:

1. Take the earliest observed target BUY timestamp as the decision cutoff.
2. Read only books with timestamp <= that cutoff.
3. Treat a book older than 3,600 seconds as missing.
4. Order the event buckets by metadata index.
5. Compute YES mid for each available bucket.
6. Compare the target's observed BUY set with:
   - top-k contiguous by YES mid, where `k` is the target's own range size;
   - window centered on the max YES mid;
   - fixed top-5 contiguous;
   - smallest window covering 50/90/95/97/99% of available YES mass;
   - smallest `k` in 4–6 covering 95/97% mass.

No settlement, winner, or PnL is read.

## Results

### High-coverage sample (>=70% book coverage)

- events: **34**
- mean coverage: **82.6%**
- target selected set contiguous: **100%**

| candidate | events | exact match | mean IoU | target coverage |
|---|---:|---:|---:|---:|
| Top-k by target k | 33 | **78.8%** | **0.929** | **95.7%** |
| Center on max mid | 27 | 66.7% | 0.881 | 92.7% |
| Fixed top-5 | 33 | 27.3% | 0.830 | 94.1% |
| 50% mass window | 5 | 0.0% | 0.347 | 34.7% |

### Sensitivity sample (>=50% book coverage)

- events: **97**
- mean coverage: **66.4%**
- target selected set contiguous: **99.0%**

| candidate | events | exact match | mean IoU | target coverage |
|---|---:|---:|---:|---:|
| Top-k by target k | 56 | **69.6%** | **0.883** | **92.3%** |
| Center on max mid | 39 | 69.2% | 0.890 | 93.3% |
| Fixed top-5 | 56 | 23.2% | 0.799 | 90.6% |
| 95% mass, k in 4–6 | 67 | 32.8% | 0.795 | 82.8% |
| 97% mass, k in 4–6 | 67 | 29.9% | 0.782 | 85.3% |

## Interpretation

1. **The target range is contiguous.** 99% of events.
2. **Market-implied top-k is a strong baseline when k is known.** 70% exact
   match and 92% target-bucket coverage.
3. **Fixed top-5 is wrong.** The target's k varies, mostly 4–6 but sometimes
   3, 7, or more.
4. **The target range covers almost all market-implied mass.** Median target
   YES mass fraction is 97.4%, not 50%.
5. **The target does not simply choose the smallest mass-covering window.**
   A mass-threshold rule with k in 4–6 is worse than top-k with oracle k.

The next behavioral task is to predict `k` from causal market features. Until
that is done, a full policy replay would be fitting the wrong selection layer.

## Limitations

- The earliest observed BUY is a proxy for the decision time, not the actual
  order-submission time.
- Book coverage is partial; only 34 events meet the 70% gate and 97 meet the
  50% gate.
- Target BUY fills do not reveal unfilled quotes or cancellations.
- A match to a market-implied range is behavioral evidence, not proof of intent.
- No settlement or PnL is used; this is not a profitability result.

---

## 2026-11-04 extended-sample check

The same P&L-free analysis was rerun on 2026-10-24..26 using
`behavior_sample_2026-10-24_26/`. At >=50% book coverage:

- **82 events**;
- target set contiguous: **87.8%**;
- top-k with oracle `k`: **63.2%** exact / **0.833** IoU / **88.3%**
  target coverage;
- fixed top-5: **17.5%** exact / **92.7%** target coverage.

This confirms that the earlier result was not an artifact of the small
10/14–22 sample: top-k with a known `k` remains useful but is not an exact
replication rule. See `BEHAVIOR_SAMPLE_2026-10-24_26.md` and
`STAGE_A_ROOT_CAUSE.md`.

The extended sample is not a clean economic holdout because 102/177 events use
a reconstructed full ladder and the period overlaps earlier economic research.
