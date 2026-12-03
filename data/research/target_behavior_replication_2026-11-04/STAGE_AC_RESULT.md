# Stage AC — Target-vs-Copy Attribution Result

- **Date:** 2026-11-05
- **Status:** `POST_HOC_DIAGNOSTIC_ONLY`; production **NO-GO**.
- **Promotion authority:** none.
- **Protocol:** `STAGE_AC_TARGET_VS_COPY_ATTRIBUTION_PROTOCOL.md`
- **Reproducer:** `scripts/target_vs_copy_attribution.py`
- **Independent audit:** `scripts/audit_target_vs_copy_attribution.py`
- **Tests:** `scripts/test_target_vs_copy_attribution.py`,
  `scripts/test_audit_target_vs_copy_attribution.py`
- **Artifact:** `stage_ac_target_vs_copy_attribution_2026-10-14_11-03/`

## Question

For the exact Stage AA/AB unfiltered taker cheap-YES signals, is the early
copy loss caused by the target itself losing money, or by the difference
between target fills and 5-second copy execution?

Stage AC separates the effect into three exact, additive components:

```text
copy - target_full =
  target-selection/copyability gap
+ share/outcome-composition gap within copied requests
+ same-fill execution gap
```

## Data boundary

| label | window | target signals | target shares | copy fills |
|---|---|---:|---:|---:|
| early | `2026-10-14..2026-10-26` | 4,649 | 63,008.18 | 810 |
| late | `2026-10-27..2026-11-03` | 3,548 | 49,731.34 | 692 |

The signal is unchanged: target-owned taker BUY YES, target VWAP `< 0.30`, no
freshness, size, event, price, outcome, or concentration gate.

Target economics use actual source-order shares, cost, and on-chain fees.
Copy economics use the existing frozen 5s causal book, displayed-depth sharing,
1c adverse-slippage cap, select-only replay with no MERGE/CONVERSION. The
same-fill counterfactual holds the exact copy fill size and outcome but uses
the target signal VWAP and source-order fee per share.

## Exact decomposition

| window | target full | target on copy-filled requests | same-fill target-price | copy | selection gap | share-composition gap | execution gap | copy minus target |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| early | **+$257.87 / +0.41c** | **-$277.03 / -2.04c** | -$255.19 / -2.45c | **-$280.89 / -2.69c** | **-$534.90** | +$21.84 | **-$25.70 / -0.25c** | -$538.76 |
| late | **+$470.86 / +0.95c** | **+$316.86 / +2.42c** | +$268.48 / +2.83c | **+$239.18 / +2.52c** | **-$154.00** | -$48.39 | **-$29.29 / -0.31c** | -$231.68 |

The residual of every decomposition is exactly zero.

### Interpretation

1. **Early is not a target-loss window at the full-sample level.** The target
   full point estimate is positive.
2. **The early copyable subset is already negative for the target itself.**
   The target's actual economics on the 810 requests that later produce copy
   fills are `-$277.03`, before copy price/slippage.
3. **Execution is not the sign driver.** The exact-fill execution gap is
   `-$25.70` early and `-$29.29` late, about `-0.25c` to `-0.31c` per share.
   It is stable and negative but far too small to explain the early reversal.
4. **The dominant early loss is copyability/selection.** The full-to-copied
   target selection gap is `-$534.90` early, versus `-$154.00` late.
5. **Late is not a stable rescued edge.** The late copyable subset is positive,
   but the full-window result remains hedged by unresolved inventory and a
   positive estimate that does not persist in every date.

## Target strata

| window | stratum | orders | shares | net worst | unit | coverage |
|---|---|---:|---:|---:|---:|---:|
| early | `FULL` | 4,649 | 63,008.18 | +$257.87 | +0.41c | 100.00% |
| early | `COPY_FILLED_REQUESTS` | 810 | 13,555.33 | **-$277.03** | -2.04c | 100.00% |
| early | `BOOK_MATCHED_UNFILLED` | 2,781 | 34,871.06 | +$420.17 | +1.20c | 100.00% |
| early | `NO_BOOK` | 1,058 | 14,581.79 | +$114.73 | +0.79c | 100.00% |
| early | `UNFILLED` | 3,839 | 49,452.85 | **+$534.90** | +1.08c | 100.00% |
| late | `FULL` | 3,548 | 49,731.34 | +$470.86 | +0.95c | 92.62% |
| late | `COPY_FILLED_REQUESTS` | 692 | 13,067.46 | +$316.86 | +2.42c | 95.14% |
| late | `BOOK_MATCHED_UNFILLED` | 1,645 | 19,477.28 | +$225.31 | +1.16c | 95.13% |
| late | `NO_BOOK` | 1,211 | 17,186.59 | -$71.31 | -0.41c | 88.81% |
| late | `UNFILLED` | 2,856 | 36,663.88 | +$154.00 | +0.42c | 92.45% |

The three request strata (`COPY_FILLED_REQUESTS`, `BOOK_MATCHED_UNFILLED`,
`NO_BOOK`) reconcile exactly to `FULL` in orders, shares, and net worst.

## Copy availability

| window | request coverage | fills | copy shares | copy / target shares | unresolved cost |
|---|---:|---:|---:|---:|---:|
| early | 77.24% | 810 | 10,428.31 | 16.55% | $0.00 |
| late | 65.87% | 692 | 9,474.44 | 19.05% | $21.39 |

The copy branch reproduces only one-sixth to one-fifth of target shares. The
missing share set is not neutral: in the early window it contains the target
profit, while the copy-filled requests are negative before execution.

## Uncertainty

Total-net event bootstrap uses 2,000 event resamples and sums, matching the
reported dollar totals.

| window | target full total CI95 | copy total CI95 | exact-fill execution-gap total CI95 |
|---|---|---|---:|
| early | [-$545.45, +$1,136.90] | **[-$438.96, -$102.80]** | **[-$33.47, -$17.66]** |
| late | [-$412.72, +$1,419.67] | [-$82.75, +$620.02] | **[-$34.67, -$23.79]** |

The target-full point estimates cross zero in both windows. The early copy
point estimate is negative with a fully negative CI. The exact-fill execution
cost is negative with a fully negative CI in both windows. This supports the
execution-gap measurement, not a target-alpha promotion.

Tail concentration also prevents a promotion claim: target-full leave-top5 is
`-$360.05` early and `-$354.47` late. Positive full-sample totals depend on a
small number of winning events.

## Daily stability

- Early target full is positive on 6/13 signal dates; early copy is positive
  on 3/13.
- Late target full is positive on 5/8 dates; late copy is positive on 5/8.
- The two windows do not share a stable sign pattern. Daily rows are in the
  artifact README and `RESULT.json`.

## Data accuracy

- The Stage AA/AB copy replay is independently reproduced for every frozen
  output field used by Stage AC.
- Raw order, fill, request, signal, outcome, and audit SHA-256 values match.
- The exact outcome hash is reconstructed from row-level fills and matches the
  frozen Stage AA/AB result.
- The target request partition is disjoint and reconciles in orders, shares,
  and net worst.
- Copy fill sizes, costs, target-price counterfactual, price-gap costs, fee
  credits, and execution gaps reconcile row by row.
- Independent Stage AC audit: **277 checks, 0 failed, `ok: true`**.
- MERGE and CONVERSION are disabled in the copy replay and are not used as
  alpha.

## Verification

- Focused Stage AC tests: **13 passed**.
- Independent Stage AC audit: **277 checks, 0 failed**.
- Full regression: **2,855 passed, 5 skipped in 140.53s**.
- `compileall` and `git diff --check`: PASS.
- Canonical artifact SHA-256 manifest: **PASS**.

## Decision

Stage AC does **not** justify another cheap-YES price, size, freshness, delay,
or outcome filter. The early failure is primarily a target-owned
copyability/selection problem, not a slippage problem.

The next valid research question is:

> Which decision-time observable target/order/book conditions distinguish
> target actions that remain copyable from those that disappear before a
> causal 2–5 second execution attempt?

That next question must be tested with a separately frozen protocol, causal
features only, and forward/independent evidence. No branch is promoted.
Production remains **NO-GO / no real money / no leverage**.
