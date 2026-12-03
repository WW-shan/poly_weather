# Stage G Protocol — Dynamic Two-Sided Quote Replay

- **Date:** 2026-11-04
- **Status:** pre-registered before the Stage G run; exploratory, not
  promotable.
- **Production:** NO-GO.
- **Parent evidence:** Stage B fill-outcome interpretation; Stage C inventory
  rules; Stage F static two-sided rejection.

## 1. Hypothesis

Stage F showed that static 8-hour two-sided quotes are negative. The next
behavioral question is whether the target's advantage includes **cancel/replace
and quote refresh** rather than a permanently stale quote.

Stage G tests:

> If we refresh both YES and NO bids whenever a new causal book snapshot
> arrives, does the target-conditioned quote stream improve enough to change
> the economic sign?

This is still a conditional execution replay. The target supplies the selected
condition, first-entry time, and first size. The observed first side is ignored.

## 2. Frozen protocol

- sample: 2026-10-14..21, inventory-complete target events;
- signal: first target BUY per `(event, condition)`;
- quote start: target signal time + 30 seconds;
- initial quote: latest book at or before quote start, at most 300 seconds old;
- quote refresh: on every causal book update for the condition;
- quote price: current best bid on each side;
- quote size: target first BUY size per side;
- quote validity: missing/non-positive/at-or-through-ask sides are cancelled;
- quote lifetime: until 8 hours after quote start or the event end;
- data coverage: a condition counts as book-covered if it has at least one
  causal book update inside the quote window; initial-book coverage is
  reported separately because a later book update is sufficient to start
  quoting;
- fill source: direct SELL and complement BUY prints;
- queue/fill haircut: 25% of each public print;
- no account-level queue position or order ID;
- inventory: Stage C MERGE/CONVERSION rules applied chronologically after
  fills;
- fees: zero base;
- unresolved positions: zero in `net_worst`;
- settlement: strict local outcomes.

The fill generator does **not** receive inventory feedback from Stage C while
choosing the next quote. This is a deliberate limitation: Stage G tests whether
dynamic price refresh alone changes the sign. A positive result would require a
separate inventory-feedback experiment before any promotion.

## 3. Frozen evaluation gates

Stage G is **EXPLORATORY_POSITIVE** only if all hold:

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
- Do not tune delay, quote offset, refresh frequency, size, fill haircut,
  lifetime, fee, or dates after seeing the result.
- Do not add a merge/conversion-only rescue or a post-hoc inventory cap.
- Do not use the target's observed side or observed fill price as a quote
  input.

## 5. Data budget

The selected-condition windows contain approximately:

- 237,336 book rows;
- 43,816 raw print rows.

These are small enough to filter and hold in bounded per-condition lists. The
2.8GB book tape is streamed once; it is not loaded wholesale.

## 6. Expected limitations

- selected conditions and entry times are target-oracle inputs;
- public prints do not reveal queue position, submissions, cancels, or
  account-confirmed fills;
- quote refresh is modeled on book snapshots, not the target's actual
  cancel/replace decisions;
- Stage C actions are applied after fills, not fed back into quote sizing;
- the sample overlaps prior target research and is not a pristine holdout.
