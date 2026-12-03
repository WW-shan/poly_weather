# Target First-Leg Side Behavior

- **Status:** descriptive; **major non-causality correction**.
- **Production:** NO-GO.
- **Sources:** 9-window pair-selection sample and the 10/24–26 causal
  first-leg replay.

## Correction first

The earlier summary called this the “cheaper-side rule”:

```text
buy YES if the observed first fill price <= 0.50
otherwise buy NO
```

That is **not a causal side model**. The observed fill price already contains
the target's side: a NO buy at 0.80 and a YES buy at 0.20 are both consistent
with the rule without using any pre-trade information. The 94.96% match is a
**price-side consistency identity**, not evidence that the target buys the
cheaper side.

The causal replay uses the latest YES mid at or before the first observed BUY:

```text
buy YES if pre-trade YES mid <= 0.50
otherwise buy NO
```

On the 10/24–26 sample it matches only **50.9%** of 639 covered rows. That is
chance-level. The target's side choice is not explained by mid alone.

## Original descriptive sample

Source: `data/research/end_horizon/target_pair_selection_9w_2026-10-27.json`.
Sample: 2,719 resolved target conditions across 515 city-date events.

The observed-price mapping matches **2,582 / 2,719 = 94.96%** of rows. This
number is retained only as a descriptive side-price consistency check.

Match by observed first-price band:

| first price band | rows | observed-price mapping match |
|---|---:|---:|
| 0.0–0.1 | 416 | 100% |
| 0.1–0.2 | 298 | 100% |
| 0.2–0.3 | 133 | 100% |
| 0.3–0.4 | 169 | 98.2% |
| 0.4–0.5 | 126 | 79.4% |
| 0.5–0.6 | 164 | 51.8% |
| 0.6–0.7 | 214 | 87.9% |
| 0.7–0.8 | 229 | 98.7% |
| 0.8–0.9 | 264 | 100% |
| 0.9–1.0 | 397 | 100% |

Side by observed price band:

| first price band | YES-first | NO-first |
|---|---:|---:|
| 0.0–0.1 | 594 | 0 |
| 0.1–0.2 | 169 | 0 |
| 0.2–0.3 | 150 | 1 |
| 0.3–0.4 | 169 | 12 |
| 0.4–0.5 | 65 | 56 |
| 0.5–0.6 | 43 | 150 |
| 0.6–0.7 | 10 | 202 |
| 0.7–0.8 | 1 | 244 |
| 0.8–0.9 | 0 | 294 |
| 0.9–1.0 | 0 | 559 |

This table shows the target buys YES at low YES prices and NO at high NO
prices. It does **not** show which side is cheaper relative to the pre-trade
book, because the price is the target's own fill price.

## Causal pre-trade replay

On 800 target conditions from 2026-10-24..26:

- 639 have a causal book within 3,600 seconds of the first BUY;
- pre-trade YES-mid rule accuracy: **50.9%**;
- observed-price mapping accuracy: **94.4%**;
- side distribution: 50.1% YES / 49.9% NO;
- median first size: **5 shares** (p90 8);
- median entry time: **37.7h** before resolution;
- first legs in 24–48h: **75.6%**.

Side confusion for the pre-trade mid rule:

| transition | rows |
|---|---:|
| YES observed → YES predicted | 303 |
| YES observed → NO predicted | 17 |
| NO observed → NO predicted | 22 |
| NO observed → YES predicted | 297 |

The target often buys NO while pre-trade YES mid is below 0.5, and often buys
YES while pre-trade YES mid is also below 0.5. A mid-only cheaper/favorite rule
cannot distinguish these actions.

## Interpretation

- First-leg **size** and **timing** are behaviorally supported.
- First-leg **side** is not explained by the pre-trade mid or by the observed
  fill price.
- The observed-price 94.96% figure must not be used as a Stage B gate.
- The public `first_side` field is more likely a **fill outcome** than a causal
  side decision. A two-sided maker can quote both sides; whichever quote is
  hit first becomes the observed first side. The current tape cannot separate
  that from a side decision because it lacks order submission, cancel/replace,
  and queue position.
- The Stage B side gate is therefore **DATA_BLOCKED**, not a model to keep
  tuning. Replace it with a quote/fill-process gate.
- See `SIDE_IS_FILL_DETERMINED.md`.

## Limitations

- The first observed BUY is a proxy for decision time.
- The replay does not reconstruct conversion-created inventory before the first BUY.
- The book snapshot may be stale or missing; coverage is 79.9%.
- The target's unfilled quotes and cancellations are not visible.
- The 10/24–26 sample uses reconstructed ladders for many events.
- No settlement outcome or PnL is read.

## Reproducible side diagnostic — 2026-11-04

The exploratory side model is now reproducible in
`stage_b_side_model/result.json` and `stage_b_side_model/README.md`.

- train: 1,198 pair rows from 2026-10-14..22 with a valid causal book;
- test: 639 replay rows from 2026-10-24..26;
- features: YES mid, mid-squared, distance from 0.5, hours to end, and prior
  event BUY inventory;
- excluded: observed fill price, observed side, size, and post-fill state.

| model | test side accuracy |
|---|---:|
| majority baseline | 50.1% |
| logistic, mid only | 56.5% |
| random forest, prior inventory only | 52.6% |
| logistic, mid + prior inventory | 55.4% |
| random forest, mid + prior inventory | **56.7%** |
| gradient boosting, mid + prior inventory | **56.7%** |

The frozen side gate is 90%; the model fails. The correct verdict remains
**DATA_BLOCKED_SIDE_IS_FILL_OUTCOME**, not “a better classifier will solve it.”
