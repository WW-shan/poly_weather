# P2 target-like paper arm preregistration

- Preregistered: `2026-10-30T13:01:21Z`
- Name: `shadow_target_like_q8090_low5070_v1`
- Status at registration: `PREREGISTERED_NOT_STARTED`
- Scope: research-only, cash-only, no leverage, **no parameter sweep**
- Production decision remains: **NO-GO**

## Hypothesis

A target-like NO carry desk can transfer the two least-tail-dependent observed mechanisms: cheap-pair completion in NO 0.50-0.70 and small passive NO carry in NO 0.80-0.90, with held-NO YES completion never above a $1 pair and immediate merge recycling.

## Why this one arm

- P1 65-window attribution: NO 0.80-0.90 **+$4,458.5 / +1.68c**, positive in
  5/5 months; NO 0.50-0.70 **+$2,384.6 / +0.73c**, with **+$2,271.7** from
  pair lock and only **+$113.0** residual.
- The full observed target-like sample is much thinner: all bands
  **+$18,814.9 / +0.99c**. This arm is not expected to clear the existing
  3.83c production gate; that gate remains unchanged and binding.
- One frozen mechanism test is justified. Another 0.80-0.95 boundary sweep is
  not.

## Frozen mechanism

- q sleeve: initiate **NO only**, 5 shares, NO 0.80-0.90, 24-48h.
- low sleeve: initiate **NO only**, 5 shares, NO 0.50-0.70, 24-48h.
- Held-NO YES completion is allowed at cap only when the resulting pair is
  `<= $1`; fresh YES initiation is disabled.
- `low-q` allocation, 2x FIFO stress, 30-second cycle, no weather value veto.
- Hard caps: $500 total, $20 per city-date event, $100 per city, 200 conditions.
- Do not change any other running arm.

## Study gate

Thirty continuous forward days, at least 500 fills and 100 realized events,
95% settlement coverage, positive realized cash, cash drawdown below 25% of
$500, top event contribution at most 25%, at least 20 positive days, pair
completion at least 50%, merge/buy shares at least 15%, residual cost at most
$100, city cost at most $100, event cost at most $20, 10m median markout at
least zero, and 1h median markout at least -0.5c. Settlement lag is 72h.

PASS is only a research-replication result. It does not authorize live money
or relax the existing production gates.

## Frozen command

```bash
python3 scripts/combined_shadow.py --state-dir data/shadow_target_like_q8090_low5070_v1 --max-exposure 500 --max-event 20 --max-city 100 --max-quotes 200 --q-size 5 --q-fav-size 5 --q-fav-size-min 0.80 --q-min-leg 0.80 --q-max-leg 0.90 --q-min-hours 24 --q-max-hours 48 --q-single-leg --q-no-only --q-pair-at-cap --q-pair-min-edge 0 --low-size 5 --low-min-edge 0.005 --low-min-leg 0.50 --low-max-leg 0.70 --low-single-leg --low-no-only --low-pair-at-cap --low-pair-min-edge 0 --sleeve-priority low-q --queue-mult 2.0 --combined-min-edge 0 --settle-fetch-cycles 10 --book-keep 300 --cycle 30 --minutes 100000 --no-weather-gate
```

Exact argv, code hashes, and gate thresholds are in `P2_PREREG.json`.
