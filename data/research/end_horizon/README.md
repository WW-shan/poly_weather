# Time-to-end replay (2026-10-23)

All runs use 300s books, ladder3 + ladder budget, sticky FIFO, $7.5K exposure,
NO 0.80-0.95, stable3h <= 3c, NO spread < 2c, settlements through
2026-10-23T11:00:00Z. `aggregate_horizons.json` is the machine-readable summary.

| run | windows | shares | realized | edge | positive | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| full size20 q1 | 6 | 14,239 | +$556 | 3.90c | 5/6 | $385 |
| full size100 q1 | 6 | 33,497 | +$1,177 | 3.51c | 4/6 | $945 |
| full size300 q1 | 6 | 45,051 | +$1,556 | 3.45c | 4/6 | $1,054 |
| max6 size100 q1 | 6 | 2,958 | +$267 | 9.03c | 5/6 | $348 |
| max12 size20 q1 | 7 | 4,424 | +$282 | 6.37c | 6/7 | $194 |
| max12 size100 q1 | 7 | 9,822 | +$637 | 6.49c | 6/7 | $444 |
| max12 size100 q2 | 7 | 7,102 | +$530 | 7.46c | 5/7 | $384 |
| max12 size100 q5 | 7 | 3,935 | +$439 | 11.16c | 7/7 | $286 |
| max12 size300 q1 | 7 | 15,735 | +$726 | 4.61c | 6/7 | $585 |
| max24 size100 q1 | 6 | 22,523 | +$916 | 4.07c | 4/6 | $687 |
| full size100 + late300 (12h) | 6 | 33,815 | +$1,229 | 3.63c | 4/6 | $945 |

`max6` is too thin (first window had zero fills); `max12/q5` has too few fills
for the 120h gate (about 100). `max12/q1` is the live candidate; q2 is the
queue-stress result. The seventh live full-horizon window is not scored because
markets ending 2026-10-22 are only 26.6% resolved. Marks are never used.

The `max24 size100` run reproduces the old same-day-expiry `max-end` table
exactly; it is a restricted universe, not the live full-horizon arm.
The late-size-only variant barely improves the full-horizon arm because the
250 quote slots are still dominated by long-dated conditions; a dedicated
max12 arm is the cleaner implementation.

Event concentration for max12 size100 is in
`max12_event_concentration.json`: 123 events, top event +$70.48 = 11.1% of
total realized (7.7% of positive-event sum), top-5 = 41.8%. This passes the
25% top-event gate but still needs forward monitoring.

City review is in `max12_city_concentration.json` and
`city_filter_review.json`: 43/47 cities positive, top city 15.7%, top-5 59.2%.
Moscow/Paris are positive in the target's six-month clean-NO sample, so the
local seven-day losses are not used to build an exclusion list. Mexico City is
negative in both target bands but only has two local events; watch only.
