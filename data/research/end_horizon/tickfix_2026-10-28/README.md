# Universe-tick fix and current-candidate rerun (2026-10-28)

## Bug

`audit_replay.py` rejected a b21 merge-first payload with two maker fills at
`0.036` on a market whose tick is `0.01`.  `shadow.make_quotes` preferred the
book tick (possibly stale `0.001` during a tick migration), while
`ladder_order_rows` labelled the order with the universe tick (`0.01`).  The
result was an off-grid maker order.

## Fix

`shadow.make_quotes` now uses the causal universe tick first and falls back to
the book tick only when the universe has no value.  Regression:
`scripts/test_pair_replay_queue.py::test_make_quotes_prefers_universe_tick_over_stale_book_tick`.

## Current candidate rerun

The same frozen tape and `b250_atcap3c` configuration were rerun for clean-six
and OOS at 2x/4x.  All 16 payloads pass `audit_replay.py` with 0 errors.

| scope | total | unit edge | fills | merge | settle | positive | worst maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| clean-six 2x | **+$1,322.50** | **6.939c** | 640 | +$37.04 | +$1,285.47 | 5/6 | $427.42 |
| clean-six 4x | **+$1,021.12** | **7.742c** | 365 | +$23.60 | +$997.51 | 6/6 | $386.85 |
| OOS 2x | +$380.50 | 8.692c | 169 | +$6.56 | +$373.95 | 2/2 | $130.49 |
| OOS 4x | +$300.83 | 10.574c | 97 | +$3.55 | +$297.28 | 2/2 | $117.87 |

The old clean-six numbers (+$1,324.15 / +$1,021.47) are pre-tickfix historical
evidence.  Besides b15, 4x also changes b21 (+$27.8852 / 52 fills to
+$28.0652 / 49 fills); OOS is unchanged.

Read-only paper/live parity after the fix is
`paper_live_parity_atcap_tickfix.json`: 7/7 quote rows exact, 7/7 kept exact,
0 off-grid / 0 undersized / 0 price-snapped; `audit_fills` 110 checked,
0 violations.  PID 73832 was not restarted.

Status: **NO-GO for real money.**
