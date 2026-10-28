# Pair-completion cap fraction (2026-10-28)

## Question

The target address completes most pairs near the bid, while our at-cap rule
raises the completing leg to the highest post-only price that still locks the
pair edge.  Does paying less than the full at-cap price improve the
merge/edge trade-off?

This is a single-parameter experiment.  Only
`low.pair_complete_cap_fraction` changes:

- `0.0` leaves the completion at the ordinary touch quote;
- `1.0` is the existing at-cap behaviour;
- `0.25/0.50/0.75` interpolate linearly from the ordinary touch to the hard
  cap, then floor to a valid tick and re-check the locked pair edge.

The knob only lowers a pair-completion bid; it never raises an ordinary quote
and it is not present in the live/paper profile.

## Data correction

The first b15 fraction control used the script defaults
`data/weather/pyes_ledger.jsonl` and `--mid-hist-mode book`, while the
archived at-cap baseline uses the frozen
`data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl` and
`--mid-hist-mode cycle`.  Those payloads are invalid for A/B comparison and
are quarantined under `invalid_default_pyes_book/`.

The corrected control with frozen pyes + cycle + `fraction=1.0` reproduces
the archived at-cap b15 exactly: **98 fills, $363.1844**, identical fills and
summary.  All results below use frozen pyes and cycle-boundary mid history
for all eight windows.  OOS b22/b23 have their own cycle-mode baseline:
**+$381.33** at 2x and **+$303.68** at 4x (the older +$372.98/+$292.79
values used book-mode OOS payloads and are not mixed here).

## Clean-six and OOS, 2x FIFO

| variant | clean-six | edge | merge | merge/buy | OOS | OOS edge | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1.00 (baseline) | +$1,359.66 | 7.063c | 926.60 | 4.81% | +$381.33 | 8.463c | $1,128.10 |
| 0.75 | +$1,382.34 | 7.256c | 727.00 | 3.82% | +$383.70 | 8.624c | $1,128.10 |
| 0.50 | +$1,382.53 | 7.257c | 727.00 | 3.82% | +$383.70 | 8.624c | $1,128.10 |
| 0.25 | +$1,389.20 | 7.316c | 677.50 | 3.57% | +$384.30 | 8.647c | $1,128.10 |

The best 2x point is 0.25: clean-six **+$29.54**, OOS **+$2.97**, all-eight
**+$32.50**.  But the clean-six deltas are `[+13.12, +6.87, +0.55, 0,
+9.00, 0]`; only b15 and b20 carry the gain, and the paired 95% t-CI
**[-$0.92, +$10.77]** crosses zero.  The OOS delta is only **+$2.97**.

## 4x FIFO stress

| variant | clean-six | edge | merge | merge/buy | OOS | OOS edge | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1.00 (baseline) | +$1,052.34 | 7.835c | 551.33 | 4.10% | +$303.68 | 10.536c | $786.50 |
| 0.50 | +$1,070.53 | 8.063c | 403.40 | 3.04% | +$295.81 | 10.448c | $786.50 |
| 0.25 | +$1,059.35 | 8.060c | 354.00 | 2.69% | +$295.81 | 10.448c | $786.50 |

0.50 adds **+$18.19** in clean-six but loses **-$7.87** OOS; 0.25 adds
**+$7.01** and loses **-$7.87**.  The all-eight results are **+$10.32**
(0.50) and **-$0.86** (0.25).  The gain is not robust to the queue stress
and is concentrated in the same two clean-six windows.

## Interpretation

The fraction experiment says our full at-cap completion is **slightly
overpaying** in the 2x clean-six sample: paying less reduces merge from
4.81% to 3.57% and raises unit edge from 7.063c to 7.316c.  But the gain is
small, not statistically established, and disappears or reverses OOS at 4x.
This is the opposite of a “more merge is safer” result: reducing merge
slightly improves edge here, but not enough to justify a new arm.

**Decision: keep `pair_complete_cap_fraction` absent (equivalent to 1.0) for
`b250_atcap3c`.  Do not register a new paper/live profile from this
experiment.  Keep the 0.25/0.50 variants as research hypotheses only, to be
re-tested on a genuinely new forward window or a larger independent OOS.**

## Audit

- 2x fraction payloads: **24/24 OK, 0 errors**;
- 4x fraction payloads: **16/16 OK, 0 errors**;
- cycle OOS baseline: **4/4 OK**;
- exact 1.0 control: archived b15 fills/summary identical.

Raw payloads: `raw/`; aggregates: `summary.json`; audit logs:
`audit_2x.log`, `audit_4x.log`, `audit_oos_baseline.log`.  Invalid first-run
payloads are retained only for provenance under
`invalid_default_pyes_book/` and must not be used.
