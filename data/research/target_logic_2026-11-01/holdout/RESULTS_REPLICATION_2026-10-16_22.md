# Top-Edge Pair-Assembly Replication

> Research-only holdout. Conversion is not modeled. Production remains NO-GO.

## Frozen protocol

- design sha256: `57a7adffbaad7cf43233f6db6f5ff070b0eea8e6d9ff729ba50efef6a999e50c`
- dataset role: `REPLICATION_ONLY`
- holdout: 2026-10-16 through 2026-10-22
- primary variant: `top_edge`

## Primary result

| metric | value |
|---|---:|
| eligible events | 149 |
| events with fills | 145 |
| fills | 287 |
| buy cost | $479.57 |
| fees | $0.00 |
| pair completion | 31.7% |
| merge / buy shares | 24.5% |
| merge lock | $7.02 |
| residual P&L | $-6.05 |
| unresolved cost | $0.00 |
| net P&L | **$0.97** |
| unit edge | **+0.076c/share** |
| event-bootstrap 95% CI | [$-19.80, $22.25] |
| top-5 event share | 1421.4% |
| positive dates | 3/7 |
| max positive date share | 59.1% |
| capacity-adjusted peak | $49.84 |

## Gate check

| gate | observed | result |
|---|---:|---|
| eligible_events | 149 | PASS |
| fills | 287 | PASS |
| unresolved_cost | $0.00 | PASS |
| base_net_pnl | $0.97 | PASS |
| bootstrap_ci_low | $-19.80 | FAIL |
| top5_event_share | 1421.4% | FAIL |
| max_positive_date_share | 59.1% | FAIL |
| positive_dates | 3 | FAIL |
| fee_0.5c_net_pnl | $-2.38 | FAIL |
| fill_fraction_0.5_net_pnl | $2.32 | PASS |
| capacity_adjusted_peak_open_cost | $49.84 | PASS |

> Top-5 event share can exceed 100% when a few winners are offset by losses; it is a concentration/tail metric, not a share of positive P&L.

## Verdict

REPLICATION_INCONCLUSIVE

## Variants

| variant | eligible | fills | net | unit edge | top-5 share |
|---|---:|---:|---:|---:|---:|
| top_edge | 149 | 287 | $0.97 | +0.076c | 1421.4% |
| full5 | 149 | 1765 | $10.71 | +0.143c | 346.3% |
| edges | 149 | 527 | $10.00 | +0.438c | 215.3% |
| middle3 | 149 | 1238 | $0.50 | +0.010c | 7135.5% |
| bottom_edge | 149 | 240 | $9.04 | +0.891c | 173.4% |
| top_edge_no_carry | 149 | 149 | $8.56 | +1.170c | 75.9% |

## Stress

| run | net | unit edge |
|---|---:|---:|
| fee_0.005 | $-2.38 | -0.229c |
| fee_0.01 | $-8.20 | -0.901c |
| fill_fraction_0.5 | $2.32 | +0.193c |

## Limitations

- Post-hoc candidate; this is a holdout validation, not a discovery preregistration.
- Conversion is not modeled; decoded conversion index sets are unavailable locally.
- Print-through fills, not queue-accurate.
- No account-confirmed fills, no live evidence.
- A pass only justifies forward paper research.
