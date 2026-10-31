# Target Event-Level Logic Study (2026-11-01)

## Why this study exists

Prior target research mixed three different objects:

1. **Outcome attribution** — which months, windows, price bands, or conditions made money.
2. **Execution evidence** — whether a historical print was observable and fillable.
3. **Trading logic** — what state-dependent decision the target was making.

The first two are validation layers. They are not the strategy definition. This
study starts from the third object: the target's event-level inventory path.

## Correct research question

> Given the target's current inventory, market state, event structure, and time
> to resolution, what action does it take, and what objective function explains
> that action?

The unit of analysis is a **city-date event** and its condition-level inventory
path, not a calendar window.

## Working thesis

The target is best modeled as a **state-dependent YES/NO pair-assembly and
inventory-conversion desk**:

- select a subset of buckets in a city-date event;
- acquire one leg passively, on either YES or NO;
- wait for the opposite leg;
- complete and merge only when the pair is cheap enough;
- use conversion to reshape residual inventory;
- hold a controlled residual to settlement;
- diversify across cities/events and recycle capital quickly.

Its objective is not "maximize P&L in each window." The hypothesized objective
is to maximize risk-adjusted path value from pair lock plus residual settlement,
subject to completion risk, pair-cost, capital, time, and exposure constraints.

## Non-goals

- No calendar-window P&L selection.
- No static price-band sweep as the primary strategy.
- No assumption that a trade's price has the same meaning with and without
  existing inventory.
- No promotion to live trading.
- No deletion of prior evidence. Prior artifacts are indexed and preserved.

## Required distinctions

Every analysis must distinguish:

- first leg vs completion leg;
- YES-first vs NO-first;
- naked inventory vs paired inventory;
- pair lock vs residual settlement;
- merge (capital recycling) vs conversion (value-neutral inventory reshaping);
- realized cash vs marked value vs synthetic attribution;
- decision-time information vs ex-post outcome.

## Evidence hierarchy

1. Event-level action path with decision-time state.
2. Frozen-tape replay with arrival proof.
3. Forward paper evidence with coverage and markout.
4. Account-confirmed live fills.
5. Historical outcome attribution (lowest, supporting only).

## Current decision

Research only. Production remains **NO-GO**. No real money, no leverage, and no
reduction of existing production gates.
