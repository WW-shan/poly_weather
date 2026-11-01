# Conversion-Aware Selected-Range NO Basket Backtest

- **Prereg SHA-256:** `bfac13c51ac158b23e6e4094f52e25cd6f12d4678e44c04741344a8260b7927b`
- **Status:** **REJECTED**; production remains **NO-GO**.

## Verdict

The primary conversion-completed NO basket is **negative** and loses to the direct-pair control. It does not clear the frozen gates. The conversion primitive is real, but this execution shape did not produce a repeatable edge in the 10/22–25 sample.

## Aggregate

| metric | primary conversion basket | direct-pair control |
|---|---:|---:|
| eligible events | 107 | 107 |
| completed baskets / events | 51 / 107 | 107 |
| fills | 539 | 1774 |
| buy shares | 2264.22 | 7382.03 |
| buy cost | $1773.77 | $3479.68 |
| net P&L | **-$16.11** | **+$56.50** |
| unit edge | -0.712c/share | +0.765c/share |
| event bootstrap 95% CI | [-32.59, +1.85] | [-24.82, +138.10] |
| all-unresolved-loss | -16.11 | n/a |
| top-5 event share | n/a (negative net) | 62.2% |

## Stress

| variant | net P&L | event CI95 |
|---|---:|---:|
| fee_0_5c | -32.53 | [-49.09, -14.08] |
| fee_1c | -48.96 | [-65.71, -30.24] |
| fill_50pct | -19.61 | [-37.67, -0.14] |
| fill_50pct_fee_0_5c | -35.34 | [-53.49, -15.65] |

## Date split

| date | events | completed | net P&L |
|---|---:|---:|---:|
| 2026-10-22 | 31 | 17 | -11.94 |
| 2026-10-23 | 25 | 15 | -1.63 |
| 2026-10-24 | 21 | 5 | +2.68 |
| 2026-10-25 | 30 | 14 | -5.22 |

## Why it failed

- Completed baskets: 51; pair floor is negative because the five NO legs cost more than the 4.0 cash released by conversion + three merges.
- Tail payout is zero in every completed basket: the selected range contained the eventual winner, so the six unselected YES legs expired worthless.
- Incomplete baskets: 56; these leave naked NO inventory and are negative even before unresolved-tail stress.
- Direct-pair control earns +$56.50, but its CI crosses zero and its top-5 event share is 62.2%; it is also not promotable.
- The result rejects this conversion-completed execution shape, not the existence of NegRisk conversion.

## Gates

| gate | pass |
|---|---|
| min_eligible_events | True |
| min_completed_baskets | True |
| net_positive | False |
| event_ci95_lower_positive | False |
| fee_0_5c_net_positive | False |
| fill_50pct_net_positive | False |
| all_unresolved_loss_positive | False |
| top5_event_share_below | False |
| positive_primary_dates_min | False |
| beat_direct_pair | False |

## Interpretation

The target evidence showed that conversion bits are always inside the selected bucket set and that post-conversion merges occur on the other selected buckets. The frozen strategy copied that shape. It still failed because the selected-range NO basket paid too much for the five NO legs, and the residual YES tail did not pay in this sample.

Do **not** tune this family on 10/22–25. A future attempt needs a genuinely different entry edge (better NO acquisition, a causal weather/nowledge model, or a queue-backed maker advantage), not another conversion index-set variation.
