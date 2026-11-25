# Next action

Phase 1, frozen on the 47 trade-reconciled events from `data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase0_overlap_20261125T033602Z/PHASE0_RESULT.json`:

1. Fetch each event's target activity from event inception through the ee9d stop; do not use later activity.
2. Decode MERGE, CONVERSION and REDEEM transaction evidence.
3. Reconstruct inventory at the ee9d stop from zero/initial observable state and reconcile every final balance.
4. Apply the frozen Stage C conditional MERGE/CONVERSION rules to the newly observed events.
5. Report inventory completeness separately from behavior replication. Do not run PnL in Phase 1.
6. Keep maker placement, cancellations, queue position and private fee receipts **DATA_BLOCKED**.

No live orders and no PnL.
