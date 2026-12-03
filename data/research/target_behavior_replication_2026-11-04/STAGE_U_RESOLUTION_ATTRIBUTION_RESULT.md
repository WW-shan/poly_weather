# Stage U Resolution Attribution — 2026-11-05

- **Status:** historical exploratory diagnostic; forward **DATA_BLOCKED**.
- **Production:** **NO-GO**.
- **Package:** `stage_u_resolution_attribution_2026-11-05/`
- **Reproducer:** `scripts/target_inventory_resolution_attribution.py`
- **Tests:** `scripts/test_target_inventory_resolution_attribution.py`

The frozen Stage-T select-only simulation was split into resolved PnL and
unresolved cost. Full summaries reproduce exactly: historical **398 fills /
$305.35 net worst / 95.0% coverage**; forward **82 fills / -$39.43 net worst /
25.64% coverage**.

| sample | resolved fills | unresolved fills | resolved PnL | resolved unit | unresolved cost | resolved-only CI |
|---|---:|---:|---:|---:|---:|---|
| historical 10/27–11/03 | 379 / 398 | 19 | **+$318.83** | +6.20c | $13.48 | [+$0.28, +$4.18] |
| forward 11/04 | 22 / 82 | 60 | **+$3.31** | +1.08c | $42.75 | [-$2.51, +$5.16] |

The historical result is not promotable: leave-top5 is **-$14.85**, and the
main context CIs cross zero. The forward result is one Jeddah event
(**+$13.60**); all other resolved events sum to **-$10.29**. `PRIOR_YES_ONLY`
and `BOTH_SIDES` are negative on forward resolved fills.

Execution gap is not the main explanation: forward copy pays only **+0.60c**
versus target signal price, with **$5.88** total extra cost and **82.0%**
mean fill ratio. The recorded-tape mean book wait is 75.4s after the 30s
copy delay; this is a backtest latency measure, not necessarily live-feed
latency.

This diagnostic adds no gate and no MERGE/CONVERSION assumption. The next valid
step is to wait for the existing 95% settlement-coverage and 100-fill gates, not
to tune a new subset on 22 resolved fills. See the package README and
`COMPARISON.json` for exact per-context tables.
