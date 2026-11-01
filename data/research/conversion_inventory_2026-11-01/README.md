# Conversion-Aware Inventory Research (2026-11-01)

- **Status:** research-only; the new strategy candidate is **REJECTED**.
- **Production decision:** **NO-GO**.
- **Scope:** decode the target's NegRisk conversions, reconstruct a conservative
  event inventory, test whether the target's conversion shape creates a
  repeatable executable edge, and archive every result.

## Correct research question

> Given the target's observed inventory and conversion state, is there a
> causal, executable strategy that survives fees, fill stress, unresolved
> inventory, and event concentration?

This is not a calendar-window or static price-band study.

## What was decoded

The frozen UTC sample `2026-10-14T00:00Z..2026-10-23T00:00Z` contains:

| metric | value |
|---|---:|
| unique CONVERSION transactions | **3,616** |
| unique events | **490** |
| decoded calldata | **3,616 / 3,616** |
| target adapter | `0xadA2005600Dec949baf300f4C6120000bDB6eAab` |
| selector | `0xc64748c4` |
| `popcount=2` / `3` / `4` | 3,367 / 239 / 10 |
| conversion cash | **$25,133.09** |
| transactions with local bucket labels | 3,369 / 3,616 |
| events without local metadata | **39** |

The full local activity-window population was also decoded: **19,474 / 19,474**
unique conversion transactions across 3,249 events. The sample is complete at
the calldata level. It is not complete at the bucket-label level: 247 sample
transactions across 39 events have placeholder `#index` labels and are excluded
from bucket-level ledger inference. Across the full population, 14,987
transactions across 2,695 older events lack local labels. No labels or index
sets were inferred from prices, titles, or `usdcSize`.

## Target policy evidence

On 431 events with no ledger error and complete settlement for the analyzed
10/14–21 panel:

| metric | value |
|---|---:|
| conversion contexts | **3,581** |
| `k=2` conversions | 3,349 / 3,581 (**93.5%**) |
| adjacent bit pairs | 1,288 / 3,581 (**36.0%**) |
| bits inside target's traded bucket set | **3,581 / 3,581** |
| selected NO inventory before conversion | **3,581 / 3,581** |
| complement NO inventory before conversion | 2,039 / 3,581 |
| complement YES inventory before conversion | 3,430 / 3,581 |
| minted YES shares | 215,441.67 |
| merges within 1h | 1,613 conversions / 27,873.55 shares |
| merges within 6h | 3,062 conversions / 128,843.64 shares |
| post-conversion merges on selected buckets | **100%** |

Residual composition at settlement:

| class | YES shares | NO shares | YES value | NO value |
|---|---:|---:|---:|---:|
| selected conversion bit | 37,120.34 | 1,045.32 | $3,518.67 | $3,742.97 |
| selected other | 59,140.15 | 30.52 | $345.53 | $251.86 |
| unselected | 126,154.63 | 0.00 | **$0.00** | $0.00 |

The descriptive target panel is positive (**+$1,885.23** cash plus residual
across 431 events; conversion-positive events mean **+$4.42/event**), but this
is selection- and execution-conditioned, not a causal edge available to us.

The key finding is that conversion is a **selected-bucket inventory reshaping**
operation. The target burns NO in selected bits, mints YES on the complement,
then buys NO and merges almost entirely on the other selected buckets. The
unselected YES tail was worthless in this sample; the residual value came from
selected buckets.

## New strategy and result

The frozen candidate was a **conversion-completed selected-range NO basket**:

1. at 30h before end, select the top five contiguous buckets by YES mid;
2. quote NO on all five at best bid + one tick, 5 shares each, 24–48h before end;
3. if all five fill, convert the two highest-YES selected NO legs;
4. merge the other three selected NO legs with the minted YES;
5. hold the unselected YES tail to settlement.

Sample: `2026-10-22..25`, 196 events in the causal catalog, 107 eligible with
book/settlement coverage. The candidate is rejected:

| metric | conversion basket | direct-pair control |
|---|---:|---:|
| completed baskets | 51 / 107 | 107 events |
| fills | 539 | 1,774 |
| buy cost | $1,773.77 | $3,479.68 |
| net P&L | **-$16.11** | **+$56.50** |
| unit edge | **-0.712c/share** | +0.765c/share |
| event bootstrap 95% CI | **[-$32.59, +$1.85]** | [-$24.82, +$138.10] |
| top-5 event share | n/a (negative) | 62.2% |

Stress results:

| variant | net P&L |
|---|---:|
| 0.5c/share/leg | -$32.53 |
| 1c/share/leg | -$48.96 |
| 50% print fill | -$19.61 |
| 50% fill + 0.5c fee | -$35.34 |

The completed baskets had negative pair floor, and the unselected tail paid
zero in every completed basket. Incomplete baskets added naked NO exposure.
The direct-pair control was positive but its CI crosses zero and its top-5
share is 62.2%; it is also not promotable.

## Why this is useful

This experiment explains the previous confusion:

- conversion is real and frequent, but not independent alpha;
- the target's conversion bits are selected-bucket inventory operations, not a
  generic tail-carry signal;
- a naive conversion-to-tail strategy holds the wrong residual and loses;
- pair lock and selected-bucket residual selection remain the open research
  questions.

## Artifacts

- `PREREG_CAPTURE.json`, `HASHES.txt` — frozen sample manifest.
- `tx_inputs_sample.jsonl` — local-only raw transaction objects for the sample.
- `decoded_conversions.json` — 3,616 decoded sample conversions.
- `CAPTURE_AUDIT.json` — calldata and metadata coverage.
- `CONVERSION_FEE_AUDIT.json` — 152/152 sampled event markets have `feeBips=0`.
- `CAPTURE_AUDIT_FULL.json` — full 19,474-transaction calldata coverage and the
  explicit label-coverage limitation.
- `RECEIPT_AUDIT.json` — 893/893 receipts for 10/22–25 are successful and
  each has exactly one `PositionsConverted` log with `amountOut == amount`.
- `analysis/CONVERSION_POLICY.md`, `analysis/ledger_metrics.json` — descriptive
  target-policy evidence.
- `backtest/PREREG.json`, `backtest/result.json`, `backtest/RESULTS.md` — frozen
  strategy, result, and rejection.
- `backtest/stress_results.json` — fee/fill stress event records.
- `DECISION.md` — production decision and next steps.

## Limitations

- 247/3,616 sample conversions lack bucket labels; 39 events are excluded from
  bucket-level inference.
- The inventory ledger starts on 10/10 and excludes events with negative or
  missing opening inventory; it is not a full lifetime cash ledger.
- The backtest uses print-through fills, not account-confirmed queue fills.
- Conversion execution is modeled with zero conversion fee; the sampled
  `feeBips` audit is zero, and fee stress is still applied to all shares.
- 10/25 was previously used in a different top-edge family; it is reported as
  a confirmation date, not a pristine sample.
- Production remains **NO-GO**.
