# Top-Edge Pair-Assembly Holdout

> Research-only holdout. Conversion is not modeled. Production remains NO-GO.

## Frozen protocol

- design sha256: `57a7adffbaad7cf43233f6db6f5ff070b0eea8e6d9ff729ba50efef6a999e50c`
- dataset role: `PRIMARY_POST_STUDY_HOLDOUT`
- holdout: 2026-10-25 through 2026-10-25
- primary variant: `top_edge`

## Primary result

| metric | value |
|---|---:|
| eligible events | 30 |
| events with fills | 28 |
| fills | 71 |
| buy cost | $108.32 |
| fees | $0.00 |
| pair completion | 35.7% |
| merge / buy shares | 27.1% |
| merge lock | $2.16 |
| residual P&L | $-1.61 |
| unresolved cost | $0.00 |
| net P&L | **$0.55** |
| unit edge | **+0.201c/share** |
| event-bootstrap 95% CI | [$-12.93, $14.53] |
| top-5 event share | 1361.1% |
| positive dates | 1/1 |
| max positive date share | 100.0% |
| capacity-adjusted peak | $40.86 |

## Gate check

| gate | observed | result |
|---|---:|---|
| eligible_events | 30 | PASS |
| fills | 71 | FAIL |
| unresolved_cost | $0.00 | PASS |
| base_net_pnl | $0.55 | PASS |
| bootstrap_ci_low | $-12.93 | FAIL |
| top5_event_share | 1361.1% | FAIL |
| fee_0.5c_net_pnl | $1.22 | PASS |
| fill_fraction_0.5_net_pnl | $1.07 | PASS |
| capacity_adjusted_peak_open_cost | $40.86 | PASS |

> Top-5 event share can exceed 100% when a few winners are offset by losses; it is a concentration/tail metric, not a share of positive P&L.
> This is a single-date sample; the multi-date stability gate is not applicable.

## Verdict

INCONCLUSIVE

## Variants

| variant | eligible | fills | net | unit edge | top-5 share |
|---|---:|---:|---:|---:|---:|
| top_edge | 30 | 71 | $0.55 | +0.201c | 1361.1% |
| full5 | 30 | 396 | $28.68 | +1.774c | 112.3% |
| edges | 30 | 117 | $4.91 | +1.023c | 241.4% |
| middle3 | 30 | 279 | $23.78 | +2.091c | 131.0% |
| bottom_edge | 30 | 46 | $4.36 | +2.104c | 149.8% |
| top_edge_no_carry | 30 | 30 | $-3.82 | -2.587c | -62.7% |

## Stress

| run | net | unit edge |
|---|---:|---:|
| fee_0.005 | $1.22 | +0.525c |
| fee_0.01 | $-0.23 | -0.118c |
| fill_fraction_0.5 | $1.07 | +0.474c |

## Limitations

- Post-hoc candidate; this is a holdout validation, not a discovery preregistration.
- Conversion is not modeled; decoded conversion index sets are unavailable locally.
- Print-through fills, not queue-accurate.
- No account-confirmed fills, no live evidence.
- A pass only justifies forward paper research.
