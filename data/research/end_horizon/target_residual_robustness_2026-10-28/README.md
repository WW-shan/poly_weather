# Target residual robustness (2026-10-28)

## Question

The target's paired-condition P&L is often summarized as one number. This audit asks whether the non-pair-lock part (residual) is a stable, broad edge or a tail-dependent directional result.

## Method

- Reconstruct paired conditions from the complete closed/open position snapshots.
- Split each condition into pair lock and residual using matched shares and YES/NO VWAPs.
- Keep only conditions with exact 0/1 final prices for inference.
- Group by month and event (city-date); bootstrap events, not conditions.
- Report condition/event top-1% and top-5% concentration and a pre/post-2026-08-05 cohort split.

## Overall

| scope | conditions | events | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|
| all_paired | 23,465 | 5,267 | +165,238 | +79,595 | +85,643 |
| resolved | 22,970 | 5,139 | +163,360 | +78,988 | +84,372 |

## Monthly resolved cohorts

| month | conditions | events | total | pair lock | residual | event p05 |
|---|---:|---:|---:|---:|---:|---:|
| 2026-05 | 5 | 5 | -27 | +15 | -42 | -19 |
| 2026-06 | 61 | 50 | +95 | +36 | +59 | -4 |
| 2026-07 | 2,525 | 889 | +7,964 | +8,347 | -384 | -14 |
| 2026-08 | 6,864 | 1,453 | +36,706 | +18,623 | +18,083 | -11 |
| 2026-09 | 7,750 | 1,516 | +73,691 | +33,170 | +40,521 | -8 |
| 2026-10 | 5,765 | 1,226 | +44,932 | +18,796 | +26,136 | -9 |

## YES entry bands (resolved)

| band | n | YES avg | YES win | edge | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.00-0.05 | 1,084 | 0.035 | 2.5% | -1.0c | +3,046 | +3,569 | -523 |
| 0.05-0.10 | 10,395 | 0.084 | 7.3% | -1.1c | -2,959 | +18,858 | -21,817 |
| 0.10-0.20 | 4,197 | 0.146 | 20.6% | +6.1c | +39,866 | +27,903 | +11,963 |
| 0.20-0.30 | 2,641 | 0.247 | 39.5% | +14.8c | +40,283 | +19,736 | +20,547 |
| 0.30-0.50 | 3,336 | 0.388 | 55.3% | +16.5c | +58,381 | +13,366 | +45,015 |
| 0.50-0.70 | 1,211 | 0.573 | 74.7% | +17.4c | +24,099 | -2,234 | +26,332 |
| 0.70-0.90 | 86 | 0.814 | 83.1% | +1.8c | +529 | -1,560 | +2,089 |
| 0.90-1.01 | 20 | 0.938 | 95.0% | +1.2c | +115 | -651 | +766 |

## Pair-cost bands (resolved)

| band | n | matched shares | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|
| <=0.95 | 8,703 | 586,038 | +140,861 | +106,358 | +34,503 |
| 0.95-1.00 | 4,166 | 223,836 | +24,851 | +5,560 | +19,291 |
| 1.00-1.05 | 5,095 | 233,723 | +2,961 | -5,860 | +8,821 |
| >1.05 | 5,006 | 234,340 | -5,312 | -27,070 | +21,758 |

## Event-cluster bootstrap (resolved)

| metric | observed | 95% CI | negative paths |
|---|---:|---:|---:|
| total | +163,360 | [+158,163, +168,491] | 0.0% |
| pair_lock | +78,988 | [+74,815, +83,166] | 0.0% |
| residual | +84,372 | [+79,093, +89,683] | 0.0% |

## Concentration (resolved)

| metric | total | condition top1% | condition top5% | event top1% | event top5% |
|---|---:|---:|---:|---:|---:|
| total | +163,360 | +29,653 | +93,738 | +9,230 | +33,270 |
| pair_lock | +78,988 | +19,590 | +52,093 | +8,953 | +25,854 |
| residual | +84,372 | +26,976 | +80,513 | +9,096 | +28,655 |

## Regime split

| cohort | conditions | events | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|
| before_2026-08-05 | 3,258 | 1,127 | +10,183 | +11,181 | -998 |
| on_or_after_2026-08-05 | 19,712 | 4,012 | +153,177 | +67,807 | +85,370 |

## Read

- Pair lock is positive in 6/6 monthly cohorts; residual is not positive every month.
- Residual event-cluster 95% CI is [+79,093, +89,683], but this is an in-sample description of the target's selected inventory, not a transferable rule.
- Residual is concentrated in large conditions: top-5% conditions contribute +80,513 of +84,372; excluding them leaves +3,860.
- The target is not pure merge: the long-run paired residual is a directional YES selection term. Pair lock is the more stable component, but it is thin and completion-dependent.

## Caveats

- Closed/open snapshots are not a continuous wallet ledger; open marks are included only in the all_paired totals and are excluded from the resolved inference.
- Pair lock and residual use VWAPs and matched shares, not individual entry timestamps. The split is an economic attribution, not proof that the target planned a directional residual.
- The 2026-08-05 regime split is by expiry date, not by entry date; conditions can span the switch.
- Event clustering removes condition-level pseudo-replication but does not remove cross-city weather correlation.
- This is descriptive. No feature in this report is a promoted trading signal.
