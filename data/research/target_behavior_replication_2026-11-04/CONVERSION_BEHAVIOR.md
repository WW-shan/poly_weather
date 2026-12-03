# Target Conversion Behavior

- **Status:** descriptive; no PnL.
- **Primary source:** `data/research/conversion_inventory_2026-11-01/`
- **Additional bit-rank analysis:** local, 3,040 two-bit contexts.

## What conversion does

Under the NegRisk identity, conversion burns NO on selected question indices,
pays cash, and mints YES on the complement. It is value-neutral at execution.
It changes which residual inventory reaches settlement.

The target uses conversion heavily:

- 3,581 conversion contexts across 413 events;
- 93.5% are `k=2`;
- 4.8% are `k=3`;
- 0.3% are `k=4`;
- 3,566 deduplicated CONVERSION rows in the primary lifecycle sample;
- 388 / 392 events contain at least one conversion.

## Selection and inventory facts

- Bits inside the target's traded bucket set: **3,581 / 3,581 = 100%**.
- Selected NO inventory present before conversion: **3,581 / 3,581 = 100%**.
- Complement NO inventory present before conversion: 2,039 / 3,581.
- Complement YES inventory present before conversion: 3,430 / 3,581.
- Post-conversion merges within 1h: 1,613 conversions / 27,873.55 shares.
- Post-conversion merges within 6h: 3,062 conversions / 128,843.64 shares.
- Selected-bucket share of post-conversion merges: **100%**.

## Residual composition

| class | YES shares | NO shares | YES value | NO value |
|---|---:|---:|---:|---:|
| selected conversion bit | 37,120.34 | 1,045.32 | $3,518.67 | $3,742.97 |
| selected other | 59,140.15 | 30.52 | $345.53 | $251.86 |
| unselected | 126,154.63 | 0.00 | **$0.00** | $0.00 |

The target does not use conversion to harvest a generic unselected YES tail.
The unselected tail was worthless in this sample. Conversion is selected-bucket
inventory reshaping.

## Bit-choice analysis

We joined 3,040 two-bit conversions to the target's selected conditions and
their first-leg fields:

| property | share |
|---|---:|
| both bits first-side NO | 60.3% |
| one NO, one YES | 33.8% |
| both bits first-side YES | 6.0% |
| most common selected-range position pair `(2,4)` | 26.4% |
| exact match to two lowest pair-cost buckets | 2.5% |
| exact match to two highest first-price buckets | 20.7% |

The bits are not simply the two cheapest or two most expensive buckets. They
are chosen from inventory that exists and that enables a merge on selected
buckets.

## Why the prior conversion basket failed

The conversion-completed selected-range NO basket lost **-$16.11**. It copied
the conversion operation but not:

- the target's selected-bucket residual choice;
- the inventory state that determines conversion bits;
- the target's fill quality and queue position.

This is why conversion alone is not a strategy.

## Next behavioral question

Given the current inventory vector, which two selected NO bits does the target
choose to convert, and what does it do immediately afterward?

This should be modeled as a state-dependent action, not a fixed basket rule.

## Stage C threshold result — 2026-11-04

The earlier bit-rank analysis stopped at descriptive shares. The new conditional
replay tested a stronger, causal rule on 417 fully reconciled events:

1. choose a NO-amount threshold from the observed NO balances;
2. convert **all** conditions whose NO inventory is at or above that threshold;
3. set the conversion amount to the minimum NO balance in the selected set;
4. choose the threshold that maximizes immediate post-conversion mergeable
   inventory, `sum_i min(YES_i_after, NO_i_after)`.

On 3,463 observed conversion actions:

- index-set exact: **83.4%**;
- amount exact: **80.6%**;
- k exact: **83.4%**;
- post-conversion selected-bucket merge share: **100.0%**.

The observed k distribution is 3,245 / 209 / 9 for k=2/3/4. The rule predicts
3,079 / 234 / 76 / 23 / 13 / 8 for k=2..7, so it still over-predicts large
threshold ties. The exact index-set result is nevertheless strong evidence that
the target converts all eligible NO positions at a chosen amount threshold,
not a fixed top-2 or cheapest-pair basket.

This is a behavioral finding, not alpha. CONVERSION remains value-neutral at
execution. See `STAGE_C_RESULT.md`.
