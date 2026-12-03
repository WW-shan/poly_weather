# Is the Target's First Side a Decision or a Fill Outcome?

- **Status:** behavioral diagnosis; no PnL.
- **Production:** NO-GO.
- **Conclusion:** the observed first side is **not established as a causal
  decision label**. The evidence is more consistent with a maker whose first
  fill is determined by which resting quote is hit.

## Why this question matters

The earlier Stage B plan treated `first_side` as a label to predict:

```text
given causal market state -> predict BUY YES or BUY NO
```

If the target is a market maker, that is the wrong object. A two-sided maker can
have no directional side decision at all: it places quotes on both sides, and
the first observed BUY is whichever quote receives a fill.

Public activity contains fills, not order submissions, cancels, or queue
positions. Therefore a side classifier trained on fills cannot distinguish:

1. the target chose YES first; from
2. the target quoted both sides and YES happened to fill first.

## Evidence

### 1. Side is close to a coin flip

On 800 target conditions from 2026-10-24..26:

| side | rows | share |
|---|---:|---:|
| YES | 401 | 50.1% |
| NO | 399 | 49.9% |

### 2. A causal mid-only rule is chance-level

Using the latest YES mid at or before the first BUY:

- rule: YES if YES mid <= 0.50, else NO;
- coverage: 639 / 800 (79.9%);
- accuracy: **50.9%**.

This is not a directional side model. It is indistinguishable from a balanced
fill process in this sample.

### 3. The 94.4% “observed-price rule” is non-causal

The rule:

```text
YES if observed first fill price <= 0.50
NO otherwise
```

matches 94.4%, but the observed price already contains the side. A NO fill at
0.80 and a YES fill at 0.20 both satisfy the rule without any pre-trade
information. This is a price-side consistency identity, not a behavioral model.

### 4. Prior event inventory does not rescue the classifier

An exploratory model used only causal pre-fill state:

- current YES mid;
- current spread and displayed depth (where available);
- time to resolution;
- number of prior target BUYs in the same event;
- prior YES/NO share counts and notional;
- prior event net YES inventory and side mix.

Train: 2026-10-14..22. Test: 2026-10-24..26.

| model | test side accuracy |
|---|---:|
| logistic | 49.5% |
| random forest | 54.8% |
| gradient boosting | 55.2% |
| random forest, prior inventory features only | 53.8% |
| random forest, mid + prior inventory | 55.7% |

This is far below the 90% Stage B side gate. The table above is the earlier
exploratory run. The reproducible common-feature run in
`stage_b_side_model/` reaches **56.7%** and is the number used in the archive
summary. Both results rule out the simple claim that side is determined by mid
or by the observable prior BUY mix.

### 5. The fill pattern is maker-like

- median first size: **5 shares**;
- p90 first size: **8 shares**;
- median entry time: **37.7h** before resolution;
- 24–48h entry share: **75.6%**;
- target pair completion: **74.7%**;
- merge / buy shares: **24.4%**;
- target post-fill markout is materially better than our forward arms.

These are consistent with small, repeated maker fills and inventory recycling,
not a one-shot directional side decision.

## Interpretation

The safest description is:

> The target is a two-sided, inventory-managing weather maker. The public
> `first_side` field is an **execution outcome**, not necessarily a strategy
> decision.

This is a hypothesis, not proof. The public tape does not contain order
submission, cancel/replace, queue position, or account-level resting quotes, so
the two explanations cannot be separated directly.

## Consequence for the protocol

- Do not use observed-price side accuracy as a Stage B gate.
- Do not train a side classifier on `first_side` and call it target replication.
- Replace the old “predict first side” gate with a **quote/fill process gate**:
  - quote placement relative to the touch;
  - cancel/replace behavior;
  - queue position and fill probability;
  - post-fill markout;
  - inventory response after each fill.
- If those order-lifecycle data are unavailable, Stage B side replication is
  **DATA_BLOCKED**, not “failed because the model is weak.”
- Size and timing remain testable from public fills.
- Completion, conversion, merge, and inventory path remain the next
  behaviorally meaningful layers.

## What can still be tested now

1. first-leg size and timing distributions;
2. pair completion and merge timing;
3. conversion index-set overlap and post-conversion merge destination;
4. selected-bucket residual composition;
5. whether a public-fill-only policy can reproduce the target's **inventory
   path**, even without predicting which side fills first.

## What cannot be claimed

- that the target “chose” the cheaper side;
- that a 94% observed-price rule is a causal side model;
- that a side classifier is target replication;
- that a PnL run from such a classifier is evidence about the target's edge.

## Related evidence

- `FIRST_LEG_SIDE.md`
- `behavior_sample_2026-10-24_26/first_leg_replay/README.md`
- `REPLICATION_PROTOCOL_DRAFT.md`
- `TARGET_BEHAVIOR_SYNTHESIS.md`
- `STAGE_A_ROOT_CAUSE.md`

## Reproducible model update — 2026-11-04

The earlier 55.7% exploratory number is now reproduced by
`scripts/target_side_model.py` and archived in `stage_b_side_model/`.

- 1,198 training rows (2026-10-14..22);
- 639 test rows (2026-10-24..26);
- best model: random forest / gradient boosting with mid + prior inventory;
- best test accuracy: **56.7%**;
- majority baseline: **50.1%**;
- frozen side gate: **90%**.

The model excludes observed fill price, observed side, size, and post-fill
state. Its failure is consistent with the two-sided-maker interpretation and
with the external null results. It is a diagnostic, not a side strategy.
