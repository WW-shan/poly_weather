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
