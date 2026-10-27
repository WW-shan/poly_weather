# Low-size 200 independent B candidate (2026-10-27)

This directory archives the controlled `low_size=200` replay evidence for the
B strategy.  It is an **independent forward A/B candidate**, not a replacement
for B and not a live-money authorization.

## What changed

Only `--low-size` changed from `150` to `200`.  Everything else is the frozen
B configuration and the same frozen data:

- q: $0.80-$0.95, 3-12h, size 200; premium 67 at >=$0.90; tail 5 at >=$0.92
- low: $0.80-$0.85, 24-48h, min-edge 3c, low-first allocation
- $7,500 cash-only exposure cap, $500 event cap, 300 quote-condition cap
- 2x FIFO queue, same cycle/book settings, same fills/settlement rules

Frozen inputs:

- `data/research/_frozen/tape_20261025T1850Z/`
- `data/research/_frozen/resolution_20261026T2042Z/`

## Verification

The 27 replay payloads in `raw/` were independently audited with
`scripts/audit_replay.py`: **27/27 windows, 0 errors**.  The audit includes
print provenance, quote/book matching, causal ticks, cash reconciliation,
intraday equity reconstruction, and settled-winner checks.  Raw payloads,
logs and hashes are in `raw/`, `audit.json`, `audit.txt` and `MANIFEST.json`.

## Results

All monetary values are USD.  `edge` is cents per bought share.

| scope | fills | shares | realized/total | edge | positive windows | min coverage | maxDD | max inventory |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 120h +72h, 4 windows | 1,768 | 52,372.76 | +$3,345.29 | **6.387c** | 4/4 | 99.36% | $1,629.88 | $5,526.74 |
| 120h +72h, 4x queue | 1,034 | 37,366.63 | +$2,834.33 | **7.585c** | 4/4 | 99.23% | $1,300.29 | $3,807.04 |
| 48h, 8 windows | 717 | 20,673.13 | +$1,073.94 | 5.195c | 7/8 | 51.26% | $1,040.33 | $3,208.72 |
| 48h, OOS 3 windows | 192 | 4,798.26 | +$359.83 | 7.499c | 3/3 | 90.59% | $739.57 | $1,869.29 |
| 48h, 8w+OOS | 909 | 25,471.39 | +$1,433.77 | 5.629c | 10/11 | 51.26% | $1,040.33 | $3,208.72 |
| 72h, 8 windows | 717 | 20,673.13 | +$1,249.66 | 6.045c | 7/8 | 90.53% | $1,040.33 | $3,208.72 |

The 48h 8w and OOS rows overlap the same session sample; the 48h/72h rows are
settlement-grace sensitivities, not the formal forward gate.  The low 48h
minimum coverage is reported as-is; it is not a full-settlement claim.

### 30-day event risk

Using the eight frozen 24h windows with +72h settlement, 20,000 bootstrap paths
at $7,500 capital and a 25% drawdown cap:

| metric | event bootstrap | day-block bootstrap |
|---|---:|---:|
| profit median | +$4,982 | +$4,453 |
| profit p05 | **+$3,276** | **+$3,407** |
| profit p01 | +$2,498 | +$2,978 |
| worst path | +$578 | +$1,987 |
| negative paths | **0%** | **0%** |
| maxDD p05 | -$633 | -$289 |
| maxDD breach | **0%** | **0%** |

This is a realized-event lower bound.  It excludes intraday open-position
marks and cannot replace the 30-day forward gate.  The source observation set
has 222 events and $232.90 unresolved cost; those costs are deducted on day
one.

## Interpretation

Low-size 200 dominates low-size 150 on every tested P&L and unit-edge
dimension, including the 120h, 48h, 72h, queue-stress and 30-day bootstrap
views.  Tail risk rises slightly: maxDD and max inventory are larger than the
150-share baseline.  The result is still in-sample historical evidence and
does not prove future execution.

The existing B arm remains the production candidate and its PID/state must not
be restarted by this experiment.  Low200 should run as an independent shadow
arm with the same 4.0c/72h gate semantics; only a forward pass can promote it.

## Forward status

The independent arm started at 2026-10-27 16:26:06 CST (initial PID 14974)
and recorded its first nonzero heartbeat quote at
**2026-10-27T08:28:07Z / 16:28:07 CST** with 35 quotes.  It uses
`config_version=2`, `queue_mult=2.0`, `low_size=200`, the same $7,500 /
$500 / 300 caps and the same frozen tape/settlement source as B.  B's PID
64448 was not restarted.

- 120h gate: **2026-11-01T08:28:07Z / 2026-11-01 16:28:07 CST**
- 30d gate: **2026-11-26T08:28:07Z / 2026-11-26 16:28:07 CST**

The first read-only parity snapshot at 16:38:23 CST is **34/34 rows exact**
for both `row_parity` and `kept_parity`, with budget and event cap OK.  It has
no fills yet, so this is quote-plan parity, not fill-level parity.  The B arm
at 16:44 CST had 117 fills / 37 positions and **85/85 rows exact**; its PID
64448 was unchanged.

Both arms remain paper-only.  No live-money or leverage authorization follows
from this archive.

## Latest forward snapshot (2026-10-27 17:36 CST)

The low200 arm (PID 14974) has **5 fills / 2 positions / cycle 139**.  The
read-only preview is **11/11 rows exact** for both `row_parity` and
`kept_parity`, with `config_version=2`, `queue_mult=2.0`, `low_size=200`,
budget and event cap OK.  Its fill audit is **5/5 clean, 0 violations**.
This is still an early quote/fill sample and does not change the 120h/30d
gates.  Snapshot:
`paper_live_parity_2026-10-27_1736CST.json`.

## Reproduction

`summary.json` is the machine-readable aggregate.  `MANIFEST.json` records the
frozen-input pointers and SHA256 of every archived file.  Raw replay payloads
retain their embedded `effective_config` and `config`, so the only economic
input difference from B is `low_size=200`.
