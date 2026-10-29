# Q vs low sleeve isolation (2026-10-28)

> **2026-10-29 correction:** every `maxDD` column below is a mark-to-market
> drawdown, not a settlement-realized cash drawdown.  The corrected worst
> independently funded windows are low-only 2x **$200.00 / 4.00% of $5K**,
> low-only 4x **$116.47 / 2.33%**, combined 5K 2x **$299.00 / 5.98%**,
> and combined 5K 4x **$247.95 / 4.96%**.
> The combined `$256.05 / 5.12%` figure is the lower stitched event-path
> diagnostic, not a single-window risk headline.  The low-only path includes
> 10 losing settled markets and the combined path includes 40.  See
> `../realized_drawdown_2026-10-29/README.md`.

## Question

Which sleeve actually earns the main candidate's P&L, and is a low-only
portfolio a better risk-first candidate than the q+low combination?

## Setup

Same frozen tape, settlement sidecar, weather gate, 30s cycle, 300s fresh
book, 300 quotes, $500 city-date event cap, 2x/4x FIFO, sweep dedup and
at-cap completion.  The only change is which sleeve is enabled:

- **q-only:** q 200, NO 0.80–0.95, 3–12h, premium 67 @0.90, tail 5 @0.92;
  low disabled.
- **low-only:** low 250, NO 0.80–0.85, 24–48h, 3c at-cap completion;
  q disabled.
- **combined:** the current `b250_atcap3c` candidate, as control.

The low-only config is the same low sleeve used by the combined candidate, not
the older 2c hedge sleeve.

## Clean-six, size 250 low sleeve, 2x

| arm | fills | buy$ | shares | total | edge/share | merge$ | settle$ | positive | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q-only | 495 | $7,926.84 | 9,791.11 | **+$326.68** | 3.337c | +$20.71 | +$305.97 | 4/6 | $308.74 |
| low-only s250 | 191 | $7,678.21 | 9,666.17 | **+$1,035.84** | **10.716c** | +$19.13 | +$1,016.71 | **6/6** | **$187.64** |
| combined | 640 | $15,303.45 | 19,058.34 | **+$1,322.50** | 6.939c | +$37.04 | +$1,285.47 | 5/6 | $427.42 |

Low-only is clearly the mechanical edge source.  q-only is positive but
low-unit-edge; combining q adds absolute P&L but dilutes unit edge and roughly
doubles worst maxDD.

## Low-only dose

b15 only, 2x:

| low size | total | edge/share | fills | maxDD |
|---:|---:|---:|---:|---:|
| 250 | +$228.24 | 15.34c | 29 | $55.75 |
| 300 | +$233.24 | 15.35c | 30 | $58.11 |
| 400 | +$208.77 | 14.93c | 30 | $52.82 |
| 500 | +$193.98 | 14.66c | 26 | $48.56 |

Clean-six s300 is **+$1,016.42 / 10.335c / 6-of-6 / maxDD $197.72**, below
s250 on total and unit edge, but **above** s250's $187.64 mark-to-market
drawdown.  s250 is the selected low-only dose;
s400/500 are rejected.

## 4x queue stress

| clean-six | total | edge/share | positive | maxDD |
|---|---:|---:|---:|---:|
| low-only s250 | **+$910.69** | **13.080c** | **6/6** | **$187.64** |
| combined | +$1,021.12 | 7.742c | 6/6 | $386.85 |

Low-only retains 89% of combined absolute P&L while nearly doubling unit
edge and halving worst maxDD.

## OOS b22/b23 and b24

B24 is the fully settled version with 13 Gamma closed times; the old partial
sidecar runs are not used.

| window | low-only s250 2x | low-only s250 4x | combined 2x | combined 4x |
|---|---:|---:|---:|---:|
| b22 | +$42.31 | +$88.76 | +$138.96 | +$158.75 |
| b23 | +$139.98 | +$72.80 | +$241.54 | +$142.08 |
| b24 | **+$161.17** | **+$153.71** | -$105.96 | -$71.26 |

Low-only is positive in all three OOS windows at both queue assumptions,
including the b24 day where the combined arm loses.  b22+b23 alone:
low-only 2x/4x **+$182.29 / +$161.55**, combined **+$380.50 / +$300.83**.
The combined arm still has higher absolute P&L on the two good OOS days; the
low-only arm avoids the bad high-band day.

## Nine-window aggregate

Clean-six + b22 + b23 + b24:

| arm | queue | fills | buy$ | total | edge/share | positive | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| low-only s250 | 2x | 263 | $10,351.63 | **+$1,379.30** | **10.591c** | **9/9** | $189.90 |
| combined | 2x | 900 | $20,561.14 | +$1,597.05 | 6.262c | 7/9 | $465.14 |
| low-only s250 | 4x | 184 | $7,452.26 | +$1,225.95 | **13.045c** | **9/9** | **$187.64** |
| combined | 4x | 519 | $14,415.03 | +$1,250.69 | 7.057c | 8/9 | $421.05 |

At 4x queue stress the two totals are nearly identical, while low-only has
~1.85x the unit edge, half the maxDD, and 9/9 positive days.  This is the
strongest risk-first result on the current tape.

## 30-day realized-event bootstrap, low-only 4x, $5K

Using the nine windows above, 20,000 event resamples and 20,000 day-block
paths; unresolved cost is zero:

| metric | event bootstrap | day block |
|---|---:|---:|
| profit median | **+$4,087.76** | +$4,086.03 |
| profit p05 | **+$3,181.87** | +$3,579.86 |
| profit p01 | +$2,805.13 | +$3,384.21 |
| profit worst | +$1,717.00 | +$2,979.72 |
| negative paths | **0%** | **0%** |
| maxDD p05 | -$193.66 | $0.00 |
| maxDD p01 | -$263.35 | $0.00 |
| maxDD worst | -$507.06 | $0.00 |

The day-block maxDD is zero only because all nine observed days were positive;
it is not a realistic drawdown estimate.  The event bootstrap is also only 50
city-date events over nine days and excludes intraday marks.  This is a
historical lower-bound diagnostic, not a forward gate.

## Audit

- Core payloads: **30/30**, 0 errors (`audit_all_core.json`).
- B24 settled payloads: **2/2**, 0 errors with the supplemental sidecar
  (`audit_b24.json`).
- The first all-glob audit used the old b24 sidecar and failed only those two
  files; that diagnostic is under `_diag_audit/` and is not evidence.

## Decision

**Low-only s250 at-cap 3c is a new risk-first paper candidate.**  It is not a
replacement for `b250_atcap3c` yet because the combined arm has higher
absolute P&L on the good OOS days, and the low-only forward sample does not
exist.  Next action: start an independent paper arm with the exact low-only
config; do not change or restart PID 73832, and do not use real money.

## Independent paper arm (started, no forward result yet)

The low-only paper arm was started on 2026-10-28 21:12 CST:

- state: `data/shadow_combined_lowonly_m3_s250_atcap3c_8095`
- PID: **61802**
- config: q disabled (`q-size=0`, q hours 0), low 250, NO 0.80–0.85,
  24–48h, 3c at-cap completion, $5,000 exposure, $500 event cap, 300
  quotes, 2x queue, paper only.
- At cycle 7 it had **0 quotes / 0 fills** because the current book had no
  qualifying low-band touch.  This is not a strategy result or a failure;
  the forward clock has not started with a nonzero quote yet.

The arm is independent of PID 73832.  Do not start real orders from this arm
until a nonzero-quote forward sample and the same data/parity audits pass.

Status: **historical evidence only; NO-GO for real money.**
