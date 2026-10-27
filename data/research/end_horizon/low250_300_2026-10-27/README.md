# Low-size 250/300 dose response (2026-10-27)

This directory archives the exploratory `low_size` sweep for the B strategy.
Only the low sleeve size changed; the q sleeve, price bands, horizons, shared
$7,500 cash cap, $500 city-date event cap, 300-condition quote cap, 2x FIFO
queue, frozen tape, and frozen settlement are identical to B.

This is historical replay evidence.  It is **not** a forward gate, does not
replace the running B s150 paper arm, and does not authorize live money.

## Tested doses

| low size | role |
|---:|---|
| 150 | current B paper candidate |
| 200 | independent forward A/B started 2026-10-27 16:26 CST |
| 250 | selected exploratory candidate for a new forward A/B |
| 300 | upper-dose absolute-P&L A/B |

## Verification

All 54 newly archived replay payloads passed `scripts/audit_replay.py` with
the frozen universe, books, prints, resolution sidecar, and settled cache:

- 120h +72h: s250 4/4, s300 4/4
- 4x queue, 120h +72h: s250 4/4, s300 4/4
- 48h 8 windows + 3 OOS: s250/s300 22/22
- 72h 8 windows: s250 8/8, s300 8/8

Total: **54/54 windows, 0 errors**.  The audit independently rebuilds fills,
cash, merge/settlement P&L, quote/book provenance, cutoff marks, and intraday
drawdown from the frozen inputs.  Raw payloads and logs are under `raw/`;
machine-readable audit results are under `audit/`.

## Results

All monetary values are USD.  `edge` is realized P&L per bought share in
cents.  Coverage is the replay's settlement-coverage field, not a claim that
every position in every window was fully settled.

### 120h + 72h, four windows

| low size | fills | shares | total | edge | positive | min coverage | maxDD | max inventory |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 150 | 1,794 | 50,858.19 | +$3,104.88 | 6.105c | 4/4 | 99.34% | $1,619.20 | $5,388.97 |
| 200 | 1,768 | 52,372.76 | +$3,345.29 | 6.387c | 4/4 | 99.36% | $1,629.88 | $5,526.74 |
| 250 | 1,731 | 53,764.22 | +$3,592.90 | 6.683c | 4/4 | 99.38% | $1,646.59 | $5,660.88 |
| 300 | 1,723 | 55,017.56 | +$3,737.50 | 6.793c | 4/4 | 99.39% | $1,701.48 | $5,764.68 |

### 120h + 72h, 4x FIFO queue

| low size | fills | shares | total | edge | positive | min coverage | maxDD | max inventory |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 200 | 1,034 | 37,366.63 | +$2,834.33 | 7.585c | 4/4 | 99.23% | $1,300.29 | $3,807.04 |
| 250 | 1,027 | 38,682.38 | +$3,081.53 | 7.966c | 4/4 | 99.25% | $1,352.84 | $3,906.18 |
| 300 | 1,033 | 40,384.62 | +$3,377.90 | 8.364c | 4/4 | 99.28% | $1,416.27 | $4,015.21 |

The 4x result is a queue-pessimism stress test, not a forecast.  It shows that
the s250/s300 improvement is not dependent on the optimistic 2x queue.

### 48h windows

| low size | scope | fills | shares | total | edge | positive | min coverage | maxDD | max inventory |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 200 | 8w | 717 | 20,673.13 | +$1,073.94 | 5.195c | 7/8 | 51.26% | $1,040.33 | $3,208.72 |
| 250 | 8w | 699 | 21,097.35 | +$1,099.41 | 5.211c | 7/8 | 50.68% | $1,038.97 | $3,215.52 |
| 300 | 8w | 698 | 21,634.88 | +$1,092.68 | 5.051c | 7/8 | 50.76% | $1,038.97 | $3,239.64 |
| 200 | OOS 3w | 192 | 4,798.26 | +$359.83 | 7.499c | 3/3 | 90.59% | $739.57 | $1,869.29 |
| 250 | OOS 3w | 188 | 5,052.21 | +$412.93 | 8.173c | 3/3 | 90.96% | $761.89 | $1,930.09 |
| 300 | OOS 3w | 184 | 5,189.24 | +$450.22 | 8.676c | 3/3 | 91.09% | $765.82 | $1,941.51 |
| 200 | 8w+OOS | 909 | 25,471.39 | +$1,433.77 | 5.629c | 10/11 | 51.26% | $1,040.33 | $3,208.72 |
| 250 | 8w+OOS | 887 | 26,149.56 | +$1,512.33 | 5.783c | 10/11 | 50.68% | $1,038.97 | $3,215.52 |
| 300 | 8w+OOS | 882 | 26,824.11 | +$1,542.89 | 5.752c | 10/11 | 50.76% | $1,038.97 | $3,239.64 |

The low 48h coverage is reported as-is.  It is why the 72h view is also kept.

### 72h, eight windows

| low size | fills | shares | total | edge | positive | min coverage | maxDD | max inventory |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 200 | 717 | 20,673.13 | +$1,249.66 | 6.045c | 7/8 | 90.53% | $1,040.33 | $3,208.72 |
| 250 | 699 | 21,097.35 | +$1,305.63 | 6.189c | 7/8 | 90.10% | $1,038.97 | $3,215.52 |
| 300 | 698 | 21,634.88 | +$1,327.16 | 6.134c | 7/8 | 90.32% | $1,038.97 | $3,239.64 |

The common loss window is `48h__b__21` (2026-10-21 12Z to 10-22 12Z):
s200 **-$56.40**, s250 **-$96.64**, s300 **-$126.85**.  Increasing size
therefore increases the known loss tail; it is not a free improvement.

### 30-day event bootstrap

20,000 paths, $7,500 capital, 25% drawdown cap, +72h settlement, unresolved
cost deducted on day one.  This is a realized-event lower bound and excludes
intraday open-position marks.

| low size | event p05 | day-block p05 | event worst | day-block worst | event maxDD p05 | day-block maxDD p05 |
|---:|---:|---:|---:|---:|---:|---:|
| 200 | +$3,275.93 | +$3,407.06 | +$578.29 | +$1,986.51 | -$633.09 | -$289.30 |
| 250 | +$3,398.94 | +$3,472.97 | +$1,081.74 | +$1,837.56 | -$657.30 | -$347.31 |
| 300 | +$3,411.58 | +$3,462.39 | +$708.16 | +$1,619.51 | -$714.57 | -$380.56 |

## Decision

**s250 is the risk-adjusted forward A/B candidate; s300 is the upper-dose
absolute-P&L A/B.**  s250 has the best
48h and 72h all-window unit edge, a better 72h loss tail than s300, lower
bootstrap drawdown, and slightly lower inventory.  s300 has higher absolute
120h/4x P&L, but its edge advantage is only +0.11c at 120h and +0.40c at 4x,
while its known loss window and drawdown tails are worse.  This is a
risk-adjusted selection, not a claim that s250 will dominate in every future
regime.

The current B s150 paper arm remains the production candidate until the
registered 120h/30d forward gates pass.  Both s250 and s300 run as independent
shadow arms with the same 4.0c floor and 72h settlement-lag semantics; their
clocks start only at the first nonzero heartbeat quote.  No leverage, no live
orders, and no restart of the B state follow from this archive.

## Forward status

The s250 arm started at 2026-10-27 17:33:27 CST (watchdog PID 41449; shadow
PID 41565) and recorded its first nonzero heartbeat quote at
**2026-10-27T09:34:38Z / 2026-10-27 17:34:38 CST (10 quotes)**.  Its official
clock is therefore:

- 120h gate: **2026-11-01T09:34:38Z / 2026-11-01 17:34:38 CST**
- 30d gate: **2026-11-26T09:34:38Z / 2026-11-26 17:34:38 CST**

At 17:36 CST the arm had 0 fills / 0 positions; the read-only preview was
**10/10 rows exact** for both `row_parity` and `kept_parity`, with
`config_version=2`, `queue_mult=2.0`, `low_size=250`, budget and event cap
OK.  This is quote-plan parity, not fill-level parity.

The s300 arm started at 2026-10-27 17:48:37 CST (watchdog PID 47763; shadow
PID 47872) and recorded its first nonzero heartbeat quote at
**2026-10-27T09:49:47Z / 2026-10-27 17:49:47 CST (11 quotes)**.  Its official
clock is therefore:

- 120h gate: **2026-11-01T09:49:47Z / 2026-11-01 17:49:47 CST**
- 30d gate: **2026-11-26T09:49:47Z / 2026-11-26 17:49:47 CST**

At 17:51 CST it had 0 fills / 0 positions; the read-only preview was
**11/11 rows exact** for both parity checks, with `config_version=2`,
`queue_mult=2.0`, `low_size=300`, budget and event cap OK.  Snapshot:
`paper_live_parity_s300_2026-10-27_1751CST.json`.

B (PID 64448) and low200 (PID 14974) were not restarted.  Their latest
snapshots are 122 fills / 37 positions and 5 fills / 2 positions respectively;
both had exact quote rows and clean fill audits.

## Reproduction

The raw directories preserve the original replay arguments in each payload's
embedded `config` and `effective_config`.  The only economic difference from B
is `low_size` (and, for the queue-stress rows, `queue_mult=4.0`).  The frozen
inputs are:

- `data/research/_frozen/tape_20261025T1850Z/`
- `data/research/_frozen/resolution_20261026T2042Z/`

`summary.json` is the machine-readable aggregate.  `MANIFEST.json` hashes every
archived file and records the source temporary directories.
