# Low-sleeve completion removal A/B (2026-10-28)

## Question

The current low85 at-cap 3c arm earns only about 2.7% of its clean-six P&L
from merge, and only 19-23% of low-sleeve conditions complete both legs.
Does disabling the low-sleeve YES completion and holding NO to settlement
improve total P&L, or is the small merge leg doing real work?

This is a single-configuration A/B: only `--low-no-pair-completion` changes.
The q sleeve, low band 0.80-0.85, size 250, 24-48h, initiation edge 3c,
exposure/event caps, queue stress, weather gate and settlement inputs stay
fixed.

## Important interpretation caveat

`--low-no-pair-completion` is not a pure "hold the same NO inventory" switch.
The completion exception also re-enables a held-NO quote when the ordinary
two-touch edge falls below the initiation threshold.  Removing it therefore
reduces both YES completion and some subsequent NO fills.  The b20 example
`0x168053d8...` is instructive: baseline accumulated a large NO position and
won; the no-completion variant got only the first small NO fill.  The result
below is the actual effect of the config switch, not a clean decomposition of
completion alone.

## Results

| scope | total | edge | fills | merge P&L | maxDD |
|---|---:|---:|---:|---:|---:|
| clean-six 2x baseline | +$1,324.15 | 6.954c | 638 | +$36.16 | $427.42 |
| clean-six 2x no completion | **+$1,013.41** | **6.119c** | 556 | +$17.99 | $423.61 |
| clean-six 4x baseline | +$1,021.47 | 7.745c | 367 | +$23.34 | $386.85 |
| clean-six 4x no completion | **+$909.07** | **7.520c** | 319 | +$8.65 | $386.85 |
| OOS 2x baseline | +$380.50 | 8.692c | 169 | +$6.56 | $130.49 |
| OOS 2x no completion | +$346.47 | 8.611c | 153 | +$2.76 | $99.38 |
| OOS 4x baseline | +$300.83 | 10.574c | 97 | +$3.55 | $117.87 |
| OOS 4x no completion | +$268.90 | 10.611c | 85 | +$0.42 | $83.53 |

Clean-six 2x loses **-$310.74** and 5/6 windows are worse; paired 95% CI
**[-$107.92, +$4.34]**, t=-2.37.  Clean-six 4x loses **-$112.40** with a
mixed window pattern and CI **[-$56.47, +$19.00]**.  OOS loses
**-$34.03 / -$31.93**; b23 improves slightly, but b22 falls in both queue
stresses.  The completion removal also cuts merge P&L by roughly half in
clean-six.

## Audit

`audit_replay.py` rebuilt all fills, merges, settlements, marks and quote
evidence from the frozen tape and supplemental settlement cache:

**18/18 payloads OK, 0 errors** (`audit.json`, `audit.log`).  All payloads
have settlement coverage 1.0 and zero unresolved cost.

## Decision

**Reject removing low-sleeve completion.  Keep the at-cap 3c completion
rule.**  The merge leg is small but not free: removing it reduces both
completion and NO continuation, and loses total P&L in clean-six and OOS.
This does not support "more merge = safer" either; it supports the narrower
statement that this particular at-cap completion is a useful inventory and
quote-continuation mechanism.

No paper/live parameter changed.  Main candidate remains
**low85 at-cap 3c (`b250_atcap3c`)**; project remains **NO-GO for real money
and leverage**.
