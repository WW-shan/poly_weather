# Stage U Selection-Shift Diagnostics — 2026-11-05

> **Snapshot:** forward refresh `2026-11-05T2143Z` (10/39, 25.64%).
> Superseded by `STAGE_U_SELECTION_SHIFT_REFRESH_2026-11-05T0830Z.md`
> (13/39, 33.33%); retained for provenance.

- **Status:** `DIAGNOSTIC_ONLY`; forward remains `DATA_BLOCKED`.
- **Production:** **NO-GO**.
- **Reproducer:** `scripts/target_selection_shift_diagnostics.py`
- **Tests:** `scripts/test_target_selection_shift_diagnostics.py`
- **Artifact:** `stage_u_selection_shift_diagnostics_2026-11-05/`

## Question

The prior Stage-U copy branch was positive historically but negative in the
early 2026-11-04 forward slice. This diagnostic asks whether the difference is
explained by causal decision-time features, target-versus-copy selection, or
simply incomplete forward settlement.

It does not add a gate, change a parameter, re-simulate a selected subset with
freed depth, or assume MERGE/CONVERSION alpha.

## Frozen sample reconciliation

Target economics use the actual source-order shares, cost, and fees. Copy
economics use the frozen Stage-T select-only simulation.

| sample | target orders | target net worst | target resolved PnL | copy fills | copy net worst | copy coverage |
|---|---:|---:|---:|---:|---:|---:|
| historical 2026-10-27..11-03 | 2,108 | **+$715.63** | **+$869.07** | 398 | **+$305.35** | 95.00% |
| forward 2026-11-04 | 244 | **-$166.90** | **-$2.42** | 82 | **-$39.43** | 25.64% |

The forward target-selected orders are negative before copy execution. The
early forward result is therefore not explained by copy slippage alone.

## Target behavior versus copy coverage

| sample | target shares | copy shares | copy / target shares | request coverage | book-wait missing |
|---|---:|---:|---:|---:|---:|
| historical | 30,175.82 | 5,277.30 | 17.49% | 66.75% | 33.25% |
| forward | 3,509.61 | 1,043.70 | 29.74% | 93.03% | 6.56% |

The copy branch is a book-availability-selected subset of target behavior.
Historical request coverage is much lower than forward, so the historical copy
result is more selected than the target order set itself. This is a major
reason the two samples are not directly comparable.

Forward copy resolved PnL is **+$3.31**, while forward target resolved PnL is
**-$2.42**. This is a subset-selection difference, not evidence of copy alpha.

## Settlement maturity

The forward resolved subset is maturity-selected. All 40 resolved target
orders and all 22 resolved copy fills are at `days_to_event=0`. The day-1 and
day-2 buckets contain 138 target orders and 39 copy fills combined, with zero
resolved target or copy rows. The resolved subset therefore cannot represent
the full forward sample.

## Signal-date stability

| date | target net worst | target resolved PnL | copy net worst | copy resolved PnL |
|---|---:|---:|---:|---:|
| 2026-10-27 | +208.41 | +208.41 | -8.72 | -8.72 |
| 2026-10-28 | -24.64 | -24.64 | -0.33 | -0.33 |
| 2026-10-29 | +146.97 | +146.97 | +48.82 | +48.82 |
| 2026-10-30 | +182.63 | +182.63 | +48.93 | +48.93 |
| 2026-10-31 | +215.28 | +215.28 | +132.82 | +132.82 |
| 2026-11-01 | +107.07 | +107.07 | +83.46 | +83.46 |
| 2026-11-02 | -36.21 | +7.47 | +16.51 | +18.35 |
| 2026-11-03 | -83.87 | +25.89 | -16.16 | -4.51 |
| 2026-11-04 | -166.90 | -2.42 | -39.43 | +3.31 |

Target and copy are each positive on five of eight historical dates, but not
the same dates. The last two historical dates are negative for target
net-worst, and the forward date is negative for both target and copy
net-worst. The historical total is not a stable every-day edge.

## Price-bin check

Using historical target-signal price quantiles and applying the same bins to
forward:

| signal-price bin | historical target net | forward target net | historical copy net | forward copy net |
|---|---:|---:|---:|---:|
| [0.0192, 0.0300) | +164.77 | -28.60 | +38.64 | -12.45 |
| [0.0300, 0.0400) | +329.35 | -36.02 | +168.38 | -10.22 |
| [0.0400, 0.1000) | +215.16 | -50.21 | +81.94 | -12.88 |
| [0.1000, 0.2980] | +6.35 | -52.08 | +16.38 | -3.88 |

Every forward price bin is negative on a net-worst basis for both target and
copy. No price bin flips the sign. These are descriptive bins, not gates.

## Causal feature shift

The largest absolute standardized mean differences between historical and
forward target signals are modest:

| feature | historical mean | forward mean | SMD |
|---|---:|---:|---:|
| `signal_hour` | 11.22 | 9.22 | -0.283 |
| `prior_no` | 4.04 | 11.00 | +0.239 |
| `prior_total` | 58.30 | 71.48 | +0.229 |
| `prior_merge_count` | 14.14 | 17.77 | +0.212 |
| `book_wait` | 85.09 | 74.52 | -0.212 |
| `yes_mid` | 0.0944 | 0.0773 | -0.212 |
| `yes_ask_sz` | 37.57 | 27.92 | -0.202 |
| `prior_conversion_count` | 3.96 | 4.83 | +0.200 |

These shifts do not identify a defensible new gate. `signal_hour` is
calendar-confounded because forward is one UTC date. No subset was promoted.

## Data-accuracy checks

All of the following passed for both samples:

- frozen copy summary reproduction;
- target shares, cost, fee, payout, and net-worst reconciliation to the
  independent audits;
- copy shares, fills, and net-worst reconciliation to the independent audits;
- every source order is a taker buy;
- every copy execution delay is exactly 30 seconds;
- every available book timestamp is at or after the execution timestamp;
- extracted feature rows contain no settlement fields.

## Decision

No new production gate, parameter, paper arm, or live order was created. The
existing settlement-coverage and fill-count gates remain unchanged. The forward
sample remains `DATA_BLOCKED` until it reaches the already-frozen 95% coverage
and 100-fill thresholds.

The next valid evidence must come from additional forward settlement, not from
tuning a price/inventory gate on 22 resolved forward copy fills.

Production remains **NO-GO / no real money / no leverage**.
