# Phase 1 Behavior Gate

- status: **BEHAVIOR_GATE_PASSED**
- events: **47/47** evaluable and inventory-reconciled
- production: **NO-GO**

| metric | observed | threshold | result |
|---|---:|---:|---|
| minimum_evaluable_inventory_complete_events | 47 | 30 | PASS |
| merge_exact_accuracy | 0.9251336898395722 | 0.9 | PASS |
| conversion_bits_accuracy | 0.924901185770751 | 0.8 | PASS |
| conversion_amount_accuracy | 0.8972332015810277 | 0.8 | PASS |
| conversion_exact_accuracy | 0.8972332015810277 | 0.5 | PASS |
| endogenous_action_accuracy | 0.9991582491582491 | 0.99 | PASS |
| post_conversion_selected_merge_share | 1.0 | 0.95 | PASS |
| inventory_path_cosine | 0.997948873172847 | 0.99 | PASS |

This gate authorizes only the selected taker execution audit. It does not authorize PnL, paper trading, live orders, maker-queue claims or production.
