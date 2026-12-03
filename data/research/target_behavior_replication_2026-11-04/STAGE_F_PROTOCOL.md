# Stage F Protocol — Conditional Two-Sided Passive Quote Replay

- **Date:** 2026-11-04
- **Status:** pre-registered before the Stage F run; exploratory, not
  promotable.
- **Production:** NO-GO.
- **Parent evidence:** Stage B side-as-fill-outcome; Stage C inventory rules;
  Stage D/E execution results.

## 1. Hypothesis

The target's observed first side is a fill outcome, not a reliable directional
decision. A two-sided passive quote at the target's first-entry time should
therefore be a better behavioral approximation than copying only the observed
side.

This is a **conditional execution replay**, not a standalone alpha claim:

- the target's first BUY per condition supplies the selected condition, entry
  time, and size;
- we ignore the observed first side;
- we quote both YES and NO;
- the resulting first side is whichever quote fills first.

## 2. Frozen protocol

- sample: 2026-10-14..21, inventory-complete target events;
- signal: first target BUY per `(event, condition)`;
- quote time: target signal time + 30 seconds;
- quote price: current best bid for each side at quote time;
- quote size: target first BUY size on each side;
- quote validity: reject a side with missing/non-positive bid or a quote at or
  through the current ask;
- resting window: 8 hours;
- fill source: direct SELL prints and complement BUY prints;
- queue/fill haircut: 25% of each public print, allocated once across all
  competing resting orders;
- no cancel/replace in the primary run;
- inventory management: Stage C MERGE/CONVERSION rules;
- fees: zero base;
- unresolved positions: zero payout in `net_worst`, maximum residual payout in
  `net_best`;
- settlement: strict local outcomes.

The 8-hour window is taken from the target's observed median time to the
opposite BUY (8.02h in the lifecycle sample). It is not selected by scanning
Stage F PnL.

## 3. Frozen evaluation gates

The primary run is considered **EXPLORATORY_POSITIVE** only if all hold:

- at least 30 events with fills;
- at least 1,000 filled quote requests;
- settlement coverage at least 95%;
- `net_worst > 0`;
- event bootstrap 95% net lower bound > 0;
- 1c/share fee stress still positive;
- 2026-10-22..24 extension still positive;
- top-5 event share below 50%.

Even a full pass does **not** authorize paper or live trading. It only
justifies a preregistered independent sample and order-lifecycle validation.

## 4. Stop and non-tuning rules

- If the primary base case is negative, stop and archive the rejection.
- Do not tune delay, quote offset, resting window, size, fill haircut, fee, or
  date after seeing the result.
- Do not add a slippage filter or target-price override after seeing the
  result.
- Do not claim that MERGE or CONVERSION is alpha.
- Do not use the target's observed side, observed fill price, or future book
  as an input.

## 5. Expected limitations

- selected conditions and entry times are target-oracle inputs;
- public prints do not reveal queue position, submissions, cancels, or
  account-confirmed fills;
- static quotes are an approximation of a real maker's cancel/replace policy;
- the sample overlaps prior target research and is not a pristine holdout.
