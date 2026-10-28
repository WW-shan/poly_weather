# Merge controls: low90 NO band and q-sleeve at-cap (2026-10-28)

This directory tests two narrow ways to move the current `low85 at-cap 3c`
candidate toward the target's higher completion/merge profile.  Neither adds a
new market family or a live profile.  The low90 payloads are under
`../target_low90_cycle_2026-10-28/`; the q-at-cap payloads are here.

## Question

The target's 9-window activity sample has positive first-leg NO 0.80-0.90 and
NO 0.90-0.95 buckets, and its long-horizon structure is completion-heavy.  The
current candidate is deliberately narrower: low sleeve NO 0.80-0.85, q sleeve
NO 0.80-0.95, low completion at-cap 3c.  Two single-variable tests:

1. **low90**: widen only the low sleeve's NO ceiling from 0.85 to 0.90.  This
   adds long-horizon NO inventory and potentially more pairs.
2. **q-at-cap**: keep all initiation bands unchanged, but lift a held-NO q
   completion bid to the highest maker price that still locks 3c.  This is
   closer to the target's "complete what is already held" behavior.

## Inputs and controls

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Frozen resolution: `data/research/_frozen/resolution_20261026T2042Z/`
- Settlement cutoff: `2026-10-26T20:42:00Z`
- Clean-six: `b15,b16,b18,b19,b20,b21`; OOS: `b22,b23`
- 30s cycle, fresh book age 300s, weather gate on, paper-arrival filter on,
  sweep dedup on, `--mid-hist-mode cycle`
- q: 200 shares, 0.80-0.95, 3-12h, premium 67 @0.90, tail 5 @0.92
- low: 250 shares, 0.80-0.85, 24-48h, min edge 3c, at-cap 3c
- Exposure $7,500, event cap $500, max quotes 300
- FIFO queue stress: 2x and 4x

Baseline is the already-audited `low85 at-cap 3c` (`b250_atcap3c`) under the
same frozen inputs.

## Results

All values are USD except edge (cents per bought share) and maxDD (worst
window, not a combined equity curve).

| variant | scope | total | buy shares | edge | merge P&L | worst maxDD | positive |
|---|---|---:|---:|---:|---:|---:|---:|
| low85 at-cap 3c | clean-six 2x | +$1,359.66 | 19,251.68 | 7.063c | +$37.74 | $1,128.10 | 5/6 |
| low90 at-cap 3c | clean-six 2x | +$1,467.66 | 28,276.50 | 5.190c | +$54.77 | $1,370.57 | 5/6 |
| q-at-cap 3c | clean-six 2x | +$1,410.48 | 20,185.73 | 6.987c | +$47.19 | $1,241.74 | 5/6 |
| low85 at-cap 3c | clean-six 4x | +$1,052.34 | 13,431.81 | 7.835c | +$23.15 | $786.50 | — |
| low90 at-cap 3c | clean-six 4x | +$1,298.44 | 20,421.90 | 6.358c | +$30.33 | $1,014.74 | 5/6 |
| q-at-cap 3c | clean-six 4x | +$1,112.32 | 13,919.93 | 7.991c | +$33.45 | $827.34 | 6/6 |
| low85 at-cap 3c | OOS b22+b23 2x | +$381.33 | 4,505.63 | 8.463c | +$6.67 | $737.96 | 2/2 |
| low90 at-cap 3c | OOS b22+b23 2x† | +$448.43 | 6,297.45 | 7.121c | +$10.00 | $1,096.94 | 2/2 |
| q-at-cap 3c | OOS b22+b23 2x | +$446.01 | 4,824.82 | 9.244c | +$12.10 | $782.93 | 2/2 |
| low85 at-cap 3c | OOS b22+b23 4x | +$303.68 | 2,882.20 | 10.536c | +$3.56 | $463.16 | 2/2 |
| low90 at-cap 3c | OOS b22+b23 4x† | +$396.36 | 4,416.82 | 8.974c | +$2.55 | $800.10 | 2/2 |
| q-at-cap 3c | OOS b22+b23 4x | +$299.45 | 2,975.39 | 10.064c | +$5.75 | $459.94 | 2/2 |

† The original low90 b23 payload was under-settled (coverage 0.789 at 2x and
0.742 at 4x).  The rows above use the corrected b23 supplement, coverage
**1.0** at both queue stresses.  The fully covered b22-only comparison is
shown separately below; the promotion decision does not rely on the
originally missing outcomes.

> **2026-10-28 settlement correction:** the four missing b23 low90
> conditions were later resolved NO before the frozen cutoff.  With
> `target_low90_cycle_2026-10-28/supplement_resolution_20261028/`, corrected
> b23 is **+$305.19** at 2x and **+$202.96** at 4x, coverage **1.0**;
> corrected low90 OOS b22+b23 is **+$448.43 / 7.121c** and
> **+$396.36 / 8.974c**.  This is higher absolute P&L than the low85
> baseline, but low90 still has lower unit edge and worse maxDD, and its
> clean-six b20 remains negative.  The decision remains **not promoted**.

### low90: more absolute P&L, worse edge and tail

low90 adds **+$107.99** in clean-six 2x and **+$246.10** in clean-six 4x, but
it buys **9,024.82** more shares in 2x and its residual NO inventory rises
from 17,310.51 to **25,615.71** shares.  Unit edge falls from 7.063c to
**5.190c** in 2x and from 7.835c to **6.358c** in 4x.  The b20 tail is the
clearest warning:

- low85 2x b20: **+$387.78**; low90 2x b20: **−$71.09**;
- low85 4x b20: **+$178.04**; low90 4x b20: **−$124.40**.

The original b23 leg was not fully settled (coverage **0.789** at 2x and
**0.742** at 4x).  The corrected supplement is used in the table above; the
fully covered b22-only comparison is:

- 2x: low90 **+$143.24** vs baseline **+$139.74**, edge **6.065c** vs
  **7.031c**;
- 4x: low90 **+$193.40** vs baseline **+$159.15**, edge **10.769c** vs
  **11.582c**.

Even on the fully covered b22 window, low90 buys more shares and earns a
lower unit edge.  Combined with the clean-six b20 tail, this is not a robust
merge upgrade; it is more naked NO inventory with a correlated event tail.

### q-at-cap: weak, inconsistent signal

q-at-cap increases merge P&L from $37.74 to **$47.19** in clean-six 2x and
from $23.15 to **$33.45** in 4x, while buying far fewer extra shares than
low90.  But the result is not consistent:

- 2x clean-six: total **+$50.82**, edge **−0.076c**, worst maxDD **+$113.64**;
- 4x clean-six: total **+$59.98**, edge **+0.156c**, worst maxDD **+$40.84**;
- 2x OOS: total **+$64.68**, edge **+0.781c**, worst maxDD **+$44.97**;
- 4x OOS: total **−$4.23**, edge **−0.472c**, worst maxDD **−$3.22**.

The 2x clean-six paired-window deltas are
`[+2.01, +63.13, -20.54, +36.71, -27.86, -2.64]`, mean +$8.47, t=0.59,
95% CI `[-$28.23, +$45.17]`, which crosses zero.  The 4x OOS loss is small,
but the direction is not stable.  q-at-cap is therefore a **watchlist idea**,
not a promotion.

## Audit

- low90: `audit2x.json` **8/8 OK**, `audit4x.json` **8/8 OK**.
- q-at-cap: `audit2x.json` **8/8 OK**, `audit4x.json` **8/8 OK**.
- All payloads use the frozen tape, frozen resolution sidecar, explicit
  `--pyes-file`, cycle mid history, causal settlement, paper-arrival filter,
  and sweep dedup.
- Settlement coverage is 1.0 for all clean-six and q-at-cap OOS payloads.
  The original low90 b23 payload was **0.789** at 2x / **0.742** at 4x; the
  supplemental rerun is **1.0/1.0** and audits **1/1** at each stress.  The
  original low90 b23 aggregates are excluded; corrected totals are shown.

## Code change

The q-at-cap experiment required two research-only CLI flags:

- `--q-pair-at-cap`
- `--q-pair-min-edge`

They are wired through `combined_historical_replay.py` and
`combined_shadow.py`; the default is **off**.  No live profile, paper state,
or default strategy config was changed.  A regression test
`test_replay_q_pair_completion_flags` verifies the flags propagate only to
`Q_CFG`.  The low90 experiment required no code change.

## Decision

**Not promoted.**  Keep `low85 at-cap 3c` (`b250_atcap3c`) as the main
candidate.  Do not widen the low sleeve to 0.90 and do not enable q-at-cap in
the paper/live profile from this evidence.  The next research direction
remains first-leg/residual selection and actual completion quality, not a
higher merge/buy ratio.
