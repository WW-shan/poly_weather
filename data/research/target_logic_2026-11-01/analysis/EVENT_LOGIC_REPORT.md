# Target Event-Level Logic Report

> Descriptive event-level reconstruction. Not a gate or live recommendation.

## Scope

- conditions: **2,719**
- city-date events: **515**
- cities: **49**
- median buckets traded per event: **5.0**
- median available buckets per event: **11.0**
- events with both YES-first and NO-first legs: **462**

## Event geometry

- numeric events: **404**
- contiguous selected range: **385 / 404** (95.3%)
- gapped selected range: **19**
- median selected buckets per numeric event: **5.0**

| normalized position | n | YES-first | avg first price | completion | pair lock | residual | total |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.00 | 386 | 47.4% | 0.509 | 45.9% | +115.10 | +166.92 | +282.02 |
| 0.25 | 427 | 34.4% | 0.583 | 87.4% | +237.80 | -85.18 | +152.62 |
| 0.50 | 436 | 45.6% | 0.499 | 94.3% | +614.80 | -1,084.64 | -469.84 |
| 0.75 | 427 | 39.8% | 0.537 | 92.0% | +241.83 | +59.73 | +301.56 |
| 1.00 | 386 | 56.0% | 0.427 | 56.2% | +172.42 | +280.12 | +452.54 |

## All conditions

| metric | value |
|---|---:|
| pair completion | 74.7% |
| pair lock | +1,618.83 |
| residual | -84.40 |
| total | +1,534.44 |
| unit edge | 0.449c/share |
| merge / buy shares | 28.9% |
| median pair cost | 0.9799 |
| pair cost <= 1 | 68.9% |

## First-leg direction

| first side | n | completion | pair lock | residual | total | edge |
|---|---:|---:|---:|---:|---:|---:|
| no | 1,518 | 74.0% | +493.84 | +195.09 | +688.93 | 0.361c |
| yes | 1,201 | 75.5% | +1,124.99 | -279.49 | +845.50 | 0.562c |

## First-leg price/state

| state | n | completion | pair lock | residual | total | edge |
|---|---:|---:|---:|---:|---:|---:|
| no 0.20-0.30 | 1 | 0.0% | +0.00 | +2.49 | +2.49 | 67.151c |
| no 0.30-0.50 | 68 | 89.7% | +67.97 | -111.75 | -43.77 | -0.567c |
| no 0.50-0.70 | 352 | 94.9% | +440.31 | -1,349.45 | -909.15 | -1.701c |
| no 0.70-0.80 | 244 | 95.1% | +184.49 | -33.15 | +151.34 | 0.354c |
| no 0.80-0.90 | 294 | 87.8% | -14.48 | +718.76 | +704.28 | 1.646c |
| no 0.90-0.95 | 222 | 73.0% | -18.67 | +345.66 | +326.98 | 1.334c |
| no 0.95-1.00 | 337 | 22.6% | -165.77 | +622.53 | +456.76 | 2.308c |
| yes 0.00-0.05 | 416 | 47.6% | +312.34 | -282.27 | +30.08 | 0.079c |
| yes 0.05-0.10 | 178 | 85.4% | +171.26 | +245.76 | +417.02 | 1.931c |
| yes 0.10-0.20 | 169 | 91.7% | +178.22 | -34.81 | +143.41 | 0.592c |
| yes 0.20-0.30 | 150 | 93.3% | +140.96 | -56.94 | +84.02 | 0.312c |
| yes 0.30-0.50 | 234 | 91.5% | +305.63 | +95.58 | +401.21 | 1.200c |
| yes 0.50-0.70 | 53 | 88.7% | +17.72 | -247.71 | -229.99 | -3.587c |
| yes 0.70-0.80 | 1 | 100.0% | -1.15 | +0.89 | -0.25 | -0.661c |

## Pair-cost state

| state | n | pair lock | residual | total | edge |
|---|---:|---:|---:|---:|---:|
| pc<=1 | 1,399 | +3,158.31 | +492.56 | +3,650.87 | 1.733c |
| pc>1 | 631 | -1,539.48 | -811.41 | -2,350.89 | -2.282c |

## Event-level concentration

| metric | value |
|---|---:|
| positive-total events | 274/515 |
| positive-pair-lock events | 379/515 |
| top-1 event total | +193.77 |
| top-5 event total | +750.25 |
| top-10 event total | +1,149.57 |
| top-1 share | 12.6% |
| top-5 share | 48.9% |
| top-10 share | 74.9% |

## Interpretation constraints

- Pair lock is synthetic attribution, not a cash ledger.
- Residual is an outcome-dependent byproduct, not proof of weather skill.
- The 9w sample is selected and not a forward test.
- Book-feature coverage is partial; completion inference is conditional.
- Do not convert any band in this report into a new static strategy without a separate prereg.
