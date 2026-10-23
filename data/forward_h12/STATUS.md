# h12 forward arms (pre-registered 2026-10-23)

Four near-expiry arms are running in shadow mode. They are separate from the
main forward3 sample (`2026-10-23T12:30:00Z`) and must be judged separately.

| arm | size / premium | NO spread | state |
|---|---:|---:|---|
| `shadow_h12j100_8095` | 100 / 50 | < 2c | running, waiting for 00Z window |
| `shadow_h12j20_8095` | 20 / 10 | < 2c | running, waiting for 00Z window |
| `shadow_h12s4j300_8095` | 300 / 100 | < 4c | running, waiting for 00Z window |
| `shadow_h12s4j300c500_8095` | 300 / 100, event cap $500 | < 4c | running, waiting for 00Z window |

All use `--max-hours-to-end 12`, stable3h <= 3c, ladder3 + ladder budget,
300s books, 30s cycle, $7.5K exposure, join-touch execution.

The official start is the **first nonzero heartbeat quote**, recorded by
`scripts/watchdog.py` into `start.json` (and `first_quotes.json`). A partial
start file is written as soon as any arm quotes; `pending` lists arms not yet
seen and `complete` becomes true only when all four are present. The process
start time is not a valid sample start. Expected around 2026-10-24T00:00Z.

Gates are unchanged from `PLAN.md`: 120h unit >= 3.83c, fills >= 200,
buy >= $2K, realized/eq_mkt > 0, real settlement coverage >= 95%,
maxDD < 25%; 30-day unit >= 4.0c, positive cohorts >= 55%, top-event profit
<= 25%. No mark-to-market substitution. `h12s4j300` (uncapped, historical
3.97c) and `h12s4j300c500` (event cap $500, historical 4.11c) are separate
capacity/risk A/Bs; neither has passed the 30-day gate.
