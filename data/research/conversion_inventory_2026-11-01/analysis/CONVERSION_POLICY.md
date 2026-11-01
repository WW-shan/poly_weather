# Target Conversion Policy: Descriptive Evidence

- **Status:** historical/descriptive only; production remains **NO-GO**.
- **Sample:** target activity for 2026-10-14..21 events, ledger from 10/10.

## Facts

- Conversion contexts: **3581** across **413** events with conversions.
- `k=2` conversions: **3349 / 3581** (93.5%).
- Adjacent bit pairs: **1288 / 3581** (36.0%).
- Bits inside the target's traded bucket set: **3581 / 3581**.
- Selected NO inventory present before conversion: **3581 / 3581**.
- Complement NO inventory present before conversion: **2039 / 3581**.
- Complement YES inventory present before conversion: **3430 / 3581**.
- Minted YES shares: **215441.67**.
- Merges within 1h: **1613** conversions, **27873.55** shares; selected-bucket share **100.0%**.
- Merges within 6h: **3062** conversions, **128843.64** shares; selected-bucket share **100.0%**.

## Residual composition

| class | YES shares | NO shares | YES value | NO value |
|---|---:|---:|---:|---:|
| selected_conv_bit | 37120.34 | 1045.32 | 3518.67 | 3742.97 |
| selected_other | 59140.15 | 30.52 | 345.53 | 251.86 |
| unselected | 126154.63 | 0.00 | 0.00 | 0.00 |

## Event-level descriptive scoring

| group | events | net cash + residual | mean | positive |
|---|---:|---:|---:|---:|
| all | 431 | +1885.23 | +4.37 | 227 |
| conversion > 0 | 413 | +1824.18 | +4.42 | 219 |
| conversion = 0 | 18 | +61.05 | +3.39 | 8 |
| conversion >= 10 | 162 | +895.32 | +5.53 | 83 |
| conversion 1-9 | 251 | +928.86 | +3.70 | 136 |

## Interpretation

The conversion bits are always inside the target selected set, and every post-conversion merge in the sample is on another selected bucket. The unselected YES tail has zero settlement value in this sample; the residual value is concentrated in selected conversion bits and selected non-bit buckets. This is evidence for **selected-bucket inventory reshaping**, not a generic unselected-tail carry strategy.

The result does not establish a causal edge. It explains why a naive conversion-to-tail strategy can fail: it holds the wrong residual. Any next strategy must model selected-bucket residual selection, queue/fill quality, and weather selection explicitly.

## Limitations

- This is descriptive attribution, not a causal strategy result.
- The ledger starts from 10/10; events with missing opening inventory were excluded.
- Conversion cash is inventory reshaping, not alpha.
- Settlement is used only for descriptive scoring, not decision features.
- Missing bucket metadata and receipts remain limitations for the full population.
