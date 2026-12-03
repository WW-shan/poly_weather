# Stage I Protocol — FIFO Queue-Ahead Dynamic Quote Replay

- **Date:** 2026-11-04
- **Status:** pre-registered before the Stage I run; exploratory, not
  promotable.
- **Production:** NO-GO.
- **Parent evidence:** Stage G dynamic refresh; queue-reactive literature.

## 1. Hypothesis

Stage G/H used a fixed 25% print haircut. That still assumes we can capture a
fixed fraction of every eligible print, independent of displayed queue depth.
Stage I replaces that assumption with a conservative FIFO queue-ahead model:

> At each quote refresh, assume our order is behind the displayed best-bid
> depth. A public print first consumes that queue ahead; we fill only the
> excess print size, up to our remaining order size.

This is the closest public-data approximation to the target's missing queue
position. It is still not account-confirmed.

## 2. Frozen protocol

- sample: 2026-10-14..21, inventory-complete target events;
- signal: first target BUY per `(event, condition)`;
- quote start: target signal time + 30 seconds;
- initial quote: latest causal book at or before start, at most 300 seconds old;
- quote refresh: every causal book update inside the 8-hour window;
- quote price: current best bid on each side;
- quote size: target first BUY size per side;
- queue ahead at refresh: displayed best-bid size on that side;
- fill rule:
  - a print consumes `queue_ahead` first;
  - our fill is `min(remaining_order, max(0, print_size - queue_ahead))`;
  - `queue_ahead` decreases by the print size, floored at zero;
- complement prints use the same quote-side best-bid depth as queue ahead;
- no additional 25% haircut in the primary run;
- quote lifetime: 8 hours;
- inventory: Stage C MERGE/CONVERSION rules applied chronologically after
  fills;
- fees: zero base;
- unresolved positions: zero in `net_worst`;
- settlement: strict local outcomes.

## 3. Frozen evaluation gates

Stage I is **EXPLORATORY_POSITIVE** only if all hold:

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

- If the primary base case is negative or fills are too sparse, stop and
  archive the result.
- Do not tune queue-ahead fraction, delay, refresh frequency, quote offset,
  fill haircut, fee, or dates after seeing the result.
- Do not reuse the Stage G/H 25% haircut as a fallback.
- Do not use the observed first side or observed fill price as a quote input.

## 5. Expected limitations

- displayed best-bid depth is an upper bound on queue ahead, not the exact
  account-level queue;
- hidden/iceberg liquidity, cancellations ahead, and order priority are not
  observable;
- complement-channel queue dynamics are approximated by quote-side bid depth;
- selected conditions and entry times are target-oracle inputs;
- the sample overlaps prior target research and is not a pristine holdout.
