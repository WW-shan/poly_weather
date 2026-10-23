# h12 forward arms (pre-registered 2026-10-23)

Three near-expiry arms are running in shadow mode. They are separate from the
main forward3 sample (`2026-10-23T12:30:00Z`) and must be judged separately.

| arm | size / premium | NO spread | state |
|---|---:|---:|---|
| `shadow_h12j100_8095` | 100 / 50 | < 2c | running, waiting for 00Z window |
| `shadow_h12j20_8095` | 20 / 10 | < 2c | running, waiting for 00Z window |
| `shadow_h12s4j300_8095` | 300 / 100 | < 4c | running, waiting for 00Z window |

All use `--max-hours-to-end 12`, stable3h <= 3c, ladder3 + ladder budget,
300s books, 30s cycle, $7.5K exposure, join-touch execution.

The official start is the **first nonzero heartbeat quote**, recorded by
`scripts/watchdog.py` into `start.json` (and `first_quotes.json`). The process
start time is not a valid sample start. Expected around 2026-10-24T00:00Z.

Gates are unchanged from `PLAN.md`: 120h unit >= 3.83c, fills >= 200,
buy >= $2K, realized/eq_mkt > 0, real settlement coverage >= 95%,
maxDD < 25%; 30-day unit >= 4.0c, positive cohorts >= 55%, top-event profit
<= 25%. No mark-to-market substitution. `h12s4j300` is only a capacity A/B;
its historical 3.97c does not meet the 4.0c 30-day gate.
