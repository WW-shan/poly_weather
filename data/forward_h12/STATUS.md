# h12 forward arms (pre-registered 2026-10-23)

Four near-expiry arms are running in shadow mode. They are separate from the
main forward3 sample (`2026-10-23T12:30:00Z`) and must be judged separately.

| arm | size / premium | NO spread | state |
|---|---:|---:|---|
| `shadow_h12j100_8095` | 100 / 50 | < 2c | running, waiting for 00Z window |
| `shadow_h12j20_8095` | 20 / 10 | < 2c | running, waiting for 00Z window |
| `shadow_h12s4j300_8095` | 300 / 100 | < 4c | running, waiting for 00Z window |
| `shadow_h12s4j300c500_8095` | 300 / 100, event cap $500 | < 4c | running, waiting for 00Z window |
| `shadow_h12s4j300m3c500_8095` | 300 / 100, event cap $500, min 3h to end | < 4c | running, waiting for 00Z window |
| `shadow_h12s4j200m3c500_8095` | 200 / 67, event cap $500, min 3h to end | < 4c | running, waiting for 00Z window |

All use `--max-hours-to-end 12`, stable3h <= 3c, ladder3 + ladder budget,
300s books, 30s cycle, $7.5K exposure, join-touch execution.
The `m3c500` arm additionally skips the last 3 hours before close: seven-window
history is **+$1,724 / 33,011 shares / 5.22c / 6-of-7**, maxevent **$500**;
2x FIFO is **+$1,306 / 24,353 / 5.36c / 6-of-7**. It differs from `c500` only
by `--min-hours-to-end 3`.

The `s200m3c500` arm is the size-200 point of the same rule. Seven windows:
**+$1,791 / 31,566 shares / 5.67c / 6-of-7**; 2x FIFO **+$1,397 / 23,322 /
5.99c / 6-of-7**; 5x **+$890 / 12,785 / 6.96c / 5-of-7**. Its 1x A/B halves
are **6.08c / 5.01c**. It is currently the best historical absolute/edge
combination, but was selected on the same seven windows and therefore needs
the independent forward gate.

Spread sensitivity at the same size/floor/event cap: 2c **+$692 / 10,111 /
6.84c**, 3c **+$1,576 / 23,533 / 6.70c**, 4c **+$1,791 / 31,566 / 5.67c**.
The 4c arm is retained for capacity; the 3c result is a higher-edge but
lower-absolute alternative, not a new forward arm.

The official start is the **first nonzero heartbeat quote**, recorded by
`scripts/watchdog.py` into `start.json` (and `first_quotes.json`). A partial
start file is written as soon as any arm quotes; `pending` lists arms not yet
seen and `complete` becomes true only when all six are present. The process
start time is not a valid sample start. Expected around 2026-10-24T00:00Z.

Gates are unchanged from `PLAN.md`: 120h unit >= 3.83c, fills >= 200,
buy >= $2K, realized/eq_mkt > 0, real settlement coverage >= 95%,
maxDD < 25%; 30-day unit >= 4.0c, positive cohorts >= 55%, top-event profit
<= 25%. No mark-to-market substitution. `h12s4j300` (uncapped, historical
3.97c) and `h12s4j300c500` (event cap $500, historical 4.11c) are separate
capacity/risk A/Bs; neither has passed the 30-day gate.

Use `python3 scripts/forward_h12_gate.py` for a dry-run and add `--run` only
after each arm is 120h old. The runner parses carry_gate's verdict (which
exits 0 even on FAIL): PASS writes `.done`, FAIL writes `.fail`, and both are
terminal unless `--force` is used. As of 2026-10-23 23:1x CST there is still
no `start.json`; all four arms show `quotes 0`.

**Volume-filter audit:** historical `pair_shadow_replay.py` used
`min_vol24=0`, while the live shadow default is 25. Both are now configurable.
A seven-window replay with the static latest universe volume produced
**identical fills and P&L** at 0 and 25, so the filter is not binding on the
selected conditions in this sample. A point-in-time volume history has still
not been reconstructed; do not overstate this as a full live-equivalence
proof.
