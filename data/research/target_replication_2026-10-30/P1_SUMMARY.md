# P1 historical mechanism split: cheap-pair merge vs low-price NO carry

> **Evidence level:** historical attribution only. P1's forward acceptance
> items (per-sleeve pair completion, concentration, cashDD and markout over 30
> days) are not complete. The one frozen P2 arm is the forward test.

- Research window set: 65 sampled 24h target-activity windows.
- Deduplicated conditions: **21,445**
- Buy shares: **1,895,832**
- Buy cost: **$1,046,476**
- Coverage: **98.9%**
- Events: **4,965** (2,726 positive)
- Top-1 event contribution: **1.08%**; top-5: **5.01%**
- Cities positive: **45/52**

## Economic attribution

| component | USD | cents/share |
|---|---:|---:|
| pair lock | **+8,872.0** | — |
| residual | **+9,942.9** | — |
| total | **+18,814.9** | **+0.99c** |

This is the complete subset after deduplication, not the target's lifetime
headline. Pair lock is the cleaner mechanism; residual is concentrated and is
not promoted as alpha.

## Two candidate sleeves

### Cheap-pair completion, NO 0.50-0.70

| metric | value |
|---|---:|
| total | **+$2,384.6 / +0.73c** |
| pair lock | **+$2,271.7** |
| residual | **+$113.0** |
| event-bootstrap total 95% CI | **[-$231.7, +$5,108.5]** |
| negative bootstrap paths | **3.7%** |

The edge is thin and the confidence interval crosses zero, but almost all
observed profit comes from pair lock rather than residual direction. This is
why the paper arm sizes it at five shares and allows only held-NO YES
completion. Its residual mechanism is historically stronger than the q sleeve,
but the forward sample must prove that it survives.

### Low-price NO carry, NO 0.80-0.90

| metric | value |
|---|---:|
| total | **+$4,458.5 / +1.68c** |
| pair lock | **+$148.7** |
| residual | **+$4,309.7** |
| event-bootstrap total 95% CI | **[$2,299.3, +$6,527.5]** |
| negative bootstrap paths | **0.0%** |
| positive months | **5/5** |

Within this band, 0.80-0.85 is weak (`+$373.3 / +0.30c`, CI crosses zero),
while 0.85-0.90 is stronger (`+$4,085.2 / +2.91c`). However, this sleeve is
predominantly **residual/settlement carry**: residual contributes
**+$4,309.7** and pair lock only **+$148.7**. The frozen arm therefore tests
the whole 0.80-0.90 band as a small, capped carry sleeve without another
parameter sweep; it is not described as pair-lock-supported.

## Rejected shortcuts

- `NO 0.90-1.00` is profitable in this sample but is an expensive-tail
  exposure with a worse settlement mechanism; it is not added.
- Residual/conversion is not treated as independent alpha.
- MERGE is inventory recycling, not a free-money strategy.
- The production 3.83c gate remains unchanged; this research arm cannot bypass
  it.

Evidence: `activity_econ_all24h.json`, `no_favorite_bands.json`,
`NO_FAVORITE_BANDS.md`, `pair_attribution.txt`, and the upstream
`data/research/target_truth_2026-10-30/` audit.
