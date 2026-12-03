# Project Map

Treat the authoritative status ledger as dynamic. This file maps stable sources,
not current verdict values.

## Canonical Research Boundary

- Research package: `data/research/target_behavior_replication_2026-11-04/`
- Current status: the newest `data/research/target_behavior_replication_2026-11-04/RESEARCH_STATUS_*.md`
  (as of skill creation, `RESEARCH_STATUS_2026-11-06.md`)
- Research README: `data/research/target_behavior_replication_2026-11-04/README.md`
- Archive manifest: `data/research/target_behavior_replication_2026-11-04/ARCHIVE_MANIFEST.tsv`
- Prior experiment audit: `data/research/target_behavior_replication_2026-11-04/PRIOR_EXPERIMENTS_AUDIT.md`
- Replication protocol draft: `data/research/target_behavior_replication_2026-11-04/REPLICATION_PROTOCOL_DRAFT.md`
- Resource boundary: `data/research/cleanup_2026-11-06/README.md`

Research execution is paused whenever no explicit continuous mission is active.
At skill creation on 2026-11-06, Stage AL was `DATA_INCOMPLETE`, not a completed
forward result. Always re-read the latest status before applying that snapshot. The old target-v4 arm is
invalidated. MERGE-first,
pair-copy, and static-price-band searches are not to be revived without a new
identifiable mechanism or data source.

## Reusable Components

- Denominator and behavior:
  `scripts/target_behavior_denominator.py`,
  `scripts/audit_target_behavior_denominator.py`
- Selection and first leg:
  `scripts/target_selection_match.py`,
  `scripts/target_first_leg.py`
- Order lifecycle:
  `scripts/target_order_lifecycle_audit.py`,
  `scripts/audit_target_pending_order_observation.py`
- Conditional action replay:
  `scripts/target_action_sequence.py`,
  `scripts/target_action_economics.py`
- Copyability and execution:
  `scripts/target_cached_book_copyability.py`,
  `scripts/target_cached_paper_copy.py`,
  `scripts/target_chain_paper_copy.py`
- Settlement and attribution:
  `scripts/target_paper_copy_settlement.py`,
  `scripts/target_paper_copy_settlement_refresh.py`,
  `scripts/target_forward_resolution_attribution.py`
- Paper execution:
  `scripts/paper_copy_execution.py`

Before using a script, inspect its help, tests, latest result, and source hash.
Do not assume a script in `scripts/` is current merely because it exists.

## External Review Lenses

Use installed skills conditionally:

- `ml4t-point-in-time`, `ml4t-lookahead-bias`, `ml4t-data-leakage`;
- `ml4t-causal-identification`;
- `ml4t-walk-forward-cv`, `ml4t-cpcv`, `ml4t-backtest-overfitting`,
  `ml4t-deflated-sharpe`;
- `ml4t-transaction-costs`, `ml4t-cost-model`;
- `ml4t-research-operator`;
- `auto-research` for research-state and hypothesis-queue discipline;
- `define-goal` when a new research phase needs a measurable goal.

Record which skill changed a decision. Do not add tools or skills as a
substitute for identifying the data and execution mechanism.
