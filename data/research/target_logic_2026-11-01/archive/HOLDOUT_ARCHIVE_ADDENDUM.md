# Holdout and Code-Correction Archive Addendum

- **Date:** 2026-11-01
- **Scope:** incremental evidence from the execution-gate audit, post-study
  holdout, replication, and full-5 control stress.
- **Policy:** no prior evidence was deleted or overwritten.
- **Production decision:** **NO-GO**.

## Key corrections

1. `event_range_pair_pilot.simulate_event` now enforces the frozen 24–48h
   entry window.
2. `event_range_pair_pilot.main` now uses the preregistered 3,600s book age.
3. Aggregate peak-open-cost now includes fees.
4. Fee and fill-fraction stress are covered by regression tests.
5. The holdout runner now resolves its event catalog from the frozen protocol.

## Corrected pilot

The prereg-consistent full-5 pilot result is **+$4.84**, 95% CI
**[-$40.87, +$52.44]**, with 572 fills. It does not survive 0.5c fees
(**-$2.16**) or 50% print fills (**-$2.49**).

The original archived **-$4.52** and the intermediate gate-only **+$17.37**
are preserved but are not valid estimates of the frozen strategy because of the
entry-window and book-age defects respectively.

## Primary post-study holdout

2026-10-25, top-edge:

- 30 eligible events, 71 fills;
- net **+$0.55**;
- 95% CI **[-$12.93, +$14.53]**;
- top-5 share **1361.1%**;
- 0.5c fee **+$1.22**, 1c fee **-$0.23**;
- verdict **INCONCLUSIVE**.

## Replication

2026-10-16–22, top-edge:

- 149 eligible events, 287 fills;
- net **+$0.97**;
- 95% CI **[-$19.80, +$22.25]**;
- 0.5c fee **-$2.38**;
- 3/7 positive dates;
- verdict **REPLICATION_INCONCLUSIVE**.

## Full-5 control

- 10/25: +$28.68, CI [-$15.17, +$73.02]; 0.5c fee +$13.64, 1c fee +$5.17.
- replication: +$10.71, CI [-$84.11, +$105.40]; 0.5c fee +$6.53, 1c fee -$43.80.
- corrected pilot: +$4.84, CI [-$40.87, +$52.44]; 0.5c fee -$2.16.

The full-5 control is the strongest remaining research lead, but it is not
validated. No strategy is currently feasible or promotable.

## Conversion blocker

200 of 208 pilot conversion transactions lack decoded index sets. No local
calldata/receipt cache exists, and live network/RPC access failed. Conversion
was not modeled, and no index sets were inferred or fabricated.


## b25 post-study rejection and audit closure

- Frozen protocol: `holdout/LOW85_B25_PREREG.json`, SHA-256
  `19719bbc95a6c30268f4c2bb7b2f47c51493c52791c7cb6dbfc451dc4c560668`.
- Final settlement input: `holdout/b25_settled_filtered.json`, SHA-256
  `fc06bd0641ecffe875973b8e92e44ecb77e4fa53ab1be0ddf2451b3c2332816e`.
- 2x queue: 107 fills, realized **-$207.30**, unit edge **-9.389c**.
- 4x queue: 70 fills, realized **-$178.96**, unit edge **-10.009c**.
- Both final runs pass `scripts/audit_replay.py` with zero errors and identical
  independently rebuilt realized P&L.
- Even the all-unresolved-win bound is negative: **-$107.38** at 2x and
  **-$84.84** at 4x. The rejection does not depend on unresolved positions.
- The unfiltered runs are preserved but superseded by the fail-closed resolution
  check. The stale-resolution run is preserved as invalid evidence.


## Probability-side event pair research

A new event-level family was tested on 2026-10-26..30. It selected a
market-implied contiguous five-bucket range, took a state-dependent first leg,
completed only at a sub-one pair cost, merged, and held residual inventory.

- v1 exposed a post-merge state-machine bug and is preserved as invalid.
- v2 corrected the cycle state: +$12.31 resolved net, but 0.5c fee -$27.65,
  all-unresolved-loss -$22.62, top-5 share 276.2%.
- v3 added a causal `pyes_ledger` fair-value veto: +$7.04 resolved net, but
  0.5c fee -$14.99, all-unresolved-loss -$27.31, top-5 share 596.4%, and only
  one positive date.
- The all-YES control beats both policies (+$26.77 in v2, +$28.74 in v3).
- 2026-10-31 is data-blocked for confirmation at 34.6% selected settlement
  coverage and zero fully settled events.

Full archive: `data/research/probability_side_pair_2026-10-26_30/`.
Large frozen tapes and result JSONs are local-only; byte counts and SHA-256
values are in that directory's `ARCHIVE_MANIFEST.tsv`.

Production remains **NO-GO**.


## Markout, rebate, and all-YES control

The corrected probability-side versions do not show immediate negative
markout: first-leg +10m mean is **+0.131c** (v2) and **+0.163c** (v3), with a
+0.4c median. The entire gross edge is only **0.118-0.150c/share**, so a small
queue/latency haircut can eliminate it.

At a target-derived 30bp maker rebate, v2 reaches +$21.39 but its
all-unresolved-loss bound is **-$13.54**; v3 reaches +$15.01 with an
all-unresolved-loss bound of **-$19.33**. Rebates do not fix residual tail risk.

The all-YES control is the strongest simple result: +$28.74, all-loss +$3.53,
CI [-$19.00, +$75.78], top-5 share 68.2%, but 0.5c fee stress is **-$3.10**.
It is a diagnostic, not a promotable strategy. No candidate clears the gates.


## Conversion-aware inventory research

- Full local activity-window conversion population: **19,474 / 19,474** unique
transactions decoded across 3,249 events.
- Frozen 10/14–22 sample: **3,616 / 3,616** decoded across 490 events.
- 10/22–25 receipt audit: **893 / 893** successful conversions, one
`PositionsConverted` log each, `amountOut == amount`; **152 / 152** sampled
event markets have `feeBips=0`.
- 10/14–21 policy panel: **3,581** conversion contexts; **100%** of bits are
inside the target's traded bucket set; **100%** of post-conversion merges are on
selected buckets; the unselected YES tail has **$0.00** settlement value.
- Frozen 10/22–25 strategy: **REJECTED**, net **-$16.11**, unit edge
**-0.712c/share**, event CI **[-$32.59, +$1.85]**, 0.5c fee **-$32.53**, 50%
fill **-$19.61**. Direct-pair control +$56.50 but CI crosses zero and top-5
share is 62.2%; not promotable.

Full archive: `data/research/conversion_inventory_2026-11-01/`.

Production remains **NO-GO**.
