# Target First-Leg Behavioral Replay

> Research-only first-leg check. No settlement or PnL is read.

- status: `EXPLORATORY_NOT_PREREGISTERED`
- target rows: **800**
- rows with a causal book: **639** (79.9%)
- pre-trade YES-mid side accuracy: **50.9%**
- observed-price consistency (non-causal): **94.4%**
- median size: **5.000 shares**
- p90 size: **8.000 shares**
- size MAE vs constant 5: **1.983 shares**
- median time to resolution: **37.710h**
- 24–48h entry share: **75.6%**

## Side confusion

| transition | rows |
|---|---:|
| no->no | 22 |
| no->yes | 297 |
| yes->no | 17 |
| yes->yes | 303 |

## By observed first-price band

| band | rows | pre-trade side accuracy | observed-price consistency (non-causal) |
|---|---:|---:|---:|
| 0.0-0.1 | 199 | 100.0% | 100.0% |
| 0.1-0.2 | 41 | 100.0% | 100.0% |
| 0.2-0.3 | 31 | 100.0% | 100.0% |
| 0.3-0.4 | 72 | 100.0% | 95.8% |
| 0.4-0.5 | 65 | 91.8% | 63.1% |
| 0.5-0.6 | 57 | 3.8% | 71.9% |
| 0.6-0.7 | 57 | 2.0% | 98.2% |
| 0.7-0.8 | 76 | 0.0% | 98.7% |
| 0.8-0.9 | 86 | 0.0% | 100.0% |
| 0.9-1.0 | 116 | 0.0% | 100.0% |

## Limitations

- No PnL, settlement outcome, or fee is read.
- The first observed BUY is a proxy for decision time.
- Side is treated as an observed fill outcome, not a causal decision label.
- The replay does not reconstruct conversion-created inventory before the first BUY.
- The book snapshot is only as complete as the local tape.
- This is a first-leg behavioral check, not a full target replay.
