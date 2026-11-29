# Target Order Lifecycle Audit — Public On-Chain Fills

- target: `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- sample: 2026-11-29..2026-11-29
- block range: 98162960..98170346
- activity rows: 526
- sample-mapped fills: 525
- discarded unmapped logs: 135
- target-owned orders: 491
- target maker / taker orders: 369 / 122
- production: **NO-GO**

## Lifecycle

| metric | value |
|---|---:|
| fills | 525 |
| target-order fills | 504 |
| maker-order fills | 382 |
| taker-order fills | 122 |
| counterparty taker fills (not target order hashes) | 21 |
| target-owned orders | 491 |
| multi-fill orders | 13 |
| multi-transaction orders | 13 |
| same-price multi-fill orders | 9 |
| unmapped fills | 0 |

## Price integrity

| mapped fills | per-fill matched | per-fill mismatch | VWAP-resolved | unresolved | tx/side VWAP groups matched | max abs delta |
|---:|---:|---:|---:|---:|---:|---:|
| 525 | 525 | 0 | 0 | 0 | 414 | 4.999911595859885e-11 |

## Timing and price evolution of multi-fill orders

- duration seconds: {'count': 13, 'p50': 2.0, 'p90': 16.800000000000004, 'p95': 19.199999999999996, 'max': 21.0}
- absolute price change: {'count': 13, 'p50': 0.0, 'p90': 3.4294304973592216e-08, 'p95': 2.1510120549184044e-07, 'max': 4.801530597564607e-07}

## Interpretation limits

- The public event stream reveals partial fills by order hash, but not order submission, cancellation, or queue position.
- A target-signed takerOrder is included in target order aggregation; a target taking against another maker is not a target order hash.
- Event maker/taker topics alone overstate maker orders: exchange-as-taker identifies a target takerOrder.
- Price integrity compares the on-chain amount ratio with the target activity fill price.
- This audit is descriptive and does not estimate PnL or change production from NO-GO.
