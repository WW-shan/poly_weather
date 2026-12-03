# Target Behavior Sample

> Research-only sample. No settlement outcome, winner, or PnL is read.

- date range: `2026-10-24` to `2026-10-26`
- target events kept: **177**
- target conditions: **800**
- activity rows: **812**
- dropped events: **2**

## Metadata sources

- `static_metadata`: 38
- `universe_hist_full_ladder`: 102
- `universe_hist_pre_cutoff`: 37

## Drop reasons

- `missing_target_conditions`: 2

## Boundary

- The selected set is the set of conditions with an observed target BUY.
- The event cutoff is the earliest observed target BUY.
- Static metadata is preferred; otherwise the full ladder is reconstructed from `universe_hist`.
- A reconstructed ladder may include markets first observed after the cutoff; it is flagged.
- This file does not claim that the reconstructed metadata is a complete order-submission state.
