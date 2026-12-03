# Stage H Protocol — Inventory-Aware Dynamic Two-Sided Quote Replay

- **Date:** 2026-11-04
- **Status:** pre-registered before the Stage H run; exploratory, not
  promotable.
- **Production:** NO-GO.
- **Parent evidence:** Stage G dynamic quote replay; Stage C inventory rules.

## 1. Hypothesis

Stage G refreshed quotes on every book update but always reset each side to a
full target-size quote. That ignores the target's inventory state. The target
is a small-lot, inventory-recycling desk: it stops adding on an over-filled
side and recycles matched inventory through MERGE/CONVERSION.

Stage H tests:

> If each side is capped at one target-size lot of current open inventory, and
> Stage C actions are applied immediately after each fill, does the dynamic
> quote stream become economically viable?

## 2. Frozen protocol

- sample: 2026-10-14..21, inventory-complete target events;
- signal: first target BUY per `(event, condition)`;
- quote start: target signal time + 30 seconds;
- initial quote: latest causal book at or before start, at most 300 seconds old;
- quote refresh: every causal book update inside the 8-hour window;
- quote price: current best bid on each side;
- **inventory-aware side size:** at a book update,
  `size_side = min(target_first_size, max(0, target_first_size - current_open_inventory_side))`;
- quote lifetime: 8 hours;
- fill source: direct SELL and complement BUY prints;
- fill haircut: 25% of each public print;
- inventory actions: Stage C MERGE/CONVERSION applied immediately after every
  fill;
- fees: zero base;
- unresolved positions: zero in `net_worst`;
- settlement: strict local outcomes.

The one-lot cap is tied to the target's observed first size. It is a
behaviorally motivated risk rule, not a claim that the target's exact private
order-sizing rule is known. The protocol does not tune a cap grid.

## 3. Frozen evaluation gates

Stage H is **EXPLORATORY_POSITIVE** only if all hold:

- at least 30 events with fills;
- at least 1,000 filled quote events;
- at least 50% of source conditions have a causal book update in the window;
- settlement coverage at least 95%;
- `net_worst > 0`;
- event bootstrap 95% net lower bound > 0;
- 1c/share fee stress remains positive;
- 2026-10-22..24 extension remains positive;
- top-5 event share below 50%.

Passing does not authorize paper or live trading.

## 4. Stop and non-tuning rules

- If the primary base case is negative, stop and archive the rejection.
- Do not tune the one-lot cap, delay, refresh frequency, quote offset, fill
  haircut, fee, or dates after seeing the result.
- Do not add a post-hoc merge/conversion rescue.
- Do not use the observed first side or observed fill price as a quote input.

## 5. Expected limitations

- selected conditions and entry times are target-oracle inputs;
- the one-lot cap is a research risk rule, not proven target behavior;
- quotes refresh only on public book snapshots, not account-level
  cancel/replace events;
- public prints do not identify queue position;
- the sample overlaps prior target research and is not a pristine holdout.
