# Target Order Lifecycle Audit — Public On-Chain Fills

- target: `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- sample: 2026-11-23..2026-11-25
- block range: 97808858..97909354
- activity rows: 3399
- sample-mapped fills: 3569
- discarded unmapped logs: 7667
- target-owned orders: 3300
- target maker / taker orders: 2569 / 731
- production: **NO-GO**

## Lifecycle

| metric | value |
|---|---:|
| fills | 3569 |
| target-order fills | 3399 |
| maker-order fills | 2668 |
| taker-order fills | 731 |
| counterparty taker fills (not target order hashes) | 170 |
| target-owned orders | 3300 |
| multi-fill orders | 95 |
| multi-transaction orders | 95 |
| same-price multi-fill orders | 42 |
| unmapped fills | 0 |

## Price integrity

| mapped fills | per-fill matched | per-fill mismatch | VWAP-resolved | unresolved | tx/side VWAP groups matched | max abs delta |
|---:|---:|---:|---:|---:|---:|---:|
| 3569 | 3569 | 0 | 0 | 0 | 2916 | 0.0009004974999999998 |

## Timing and price evolution of multi-fill orders

- duration seconds: {'count': 95, 'p50': 0.0, 'p90': 30.60000000000001, 'p95': 47.699999999999974, 'max': 113.0}
- absolute price change: {'count': 95, 'p50': 1.0734929389855097e-08, 'p90': 1.4908836807325808e-07, 'p95': 2.9711446973279483e-07, 'max': 1.4080540692851251e-06}

## Interpretation limits

- The public event stream reveals partial fills by order hash, but not order submission, cancellation, or queue position.
- A target-signed takerOrder is included in target order aggregation; a target taking against another maker is not a target order hash.
- Event maker/taker topics alone overstate maker orders: exchange-as-taker identifies a target takerOrder.
- Price integrity compares the on-chain amount ratio with the target activity fill price.
- This audit is descriptive and does not estimate PnL or change production from NO-GO.
