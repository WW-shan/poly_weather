# Pair-Assembly Holdout and Replication

This directory contains research-only validation of the post-hoc `top_edge`
candidate from the 41-event pair-assembly pilot. Production remains **NO-GO**.

## Primary post-study holdout

Read in this order:

1. `STRATEGY_DESIGN_V2.md` — frozen v2 candidate, controls, stress, and gates.
2. `PREREG_POST_STUDY_2026-10-25.json` — machine-readable primary protocol.
3. `post_study_events_2026-10-25.json` — causal event catalog built from
   `data/tape/universe_hist.jsonl`.
4. `result_post_study_2026-10-25.json` — complete event-level result.
5. `RESULTS_POST_STUDY_2026-10-25.md` — verdict, gate check, and limitations.

Primary sample: **2026-10-25**, 49 highest-temperature events, 30
coverage-feasible events, all selected outcomes resolved. Top-edge result:
**+$0.55**, 95% CI **[-$12.93, +$14.53]**, verdict **INCONCLUSIVE**.

## Replication sample

1. `PREREG_REPLICATION_2026-10-16_22.json`
2. `result_replication_2026-10-16_22.json`
3. `RESULTS_REPLICATION_2026-10-16_22.md`

The 10/16–10/22 sample is pilot-disjoint but research-overlapping. It is **not**
an independent confirmation. Top-edge result: **+$0.97**, 95% CI
**[-$19.80, +$22.25]**, verdict **REPLICATION_INCONCLUSIVE**.

## Control stress

- `result_full5_stress_post_study.json`
- `result_full5_stress_replication.json`

The full-5 control is positive in both samples but its confidence interval
crosses zero; it is a research lead, not a promotable strategy.

## Historical v1

`STRATEGY_DESIGN.md` and `PREREG_HOLDOUT.json` are the pre-audit v1 files. They
are preserved for provenance. The v1 10/16–10/22 sample was demoted after the
coverage audit found overlap with the broader research panel.

## Evidence boundary

This is not a production gate. Conversion is not modeled; decoded conversion
index sets are unavailable locally. Fills are print-through, not queue-accurate.
A positive result would only justify forward paper research with
account-confirmed fills.
