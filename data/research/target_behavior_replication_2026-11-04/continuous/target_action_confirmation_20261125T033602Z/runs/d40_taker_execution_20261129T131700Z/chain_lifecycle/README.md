# Target Order Lifecycle Audit — Public On-Chain Fills

- target: `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- sample: 2026-11-28..2026-11-28
- block range: 98102332..98109707
- activity rows: 567
- sample-mapped fills: 575
- discarded unmapped logs: 107
- target-owned orders: 530
- target maker / taker orders: 408 / 122
- production: **NO-GO**

## Lifecycle

| metric | value |
|---|---:|
| fills | 575 |
| target-order fills | 547 |
| maker-order fills | 425 |
| taker-order fills | 122 |
| counterparty taker fills (not target order hashes) | 28 |
| target-owned orders | 530 |
| multi-fill orders | 16 |
| multi-transaction orders | 16 |
| same-price multi-fill orders | 10 |
| unmapped fills | 0 |

## Price integrity

| mapped fills | per-fill matched | per-fill mismatch | VWAP-resolved | unresolved | tx/side VWAP groups matched | max abs delta |
|---:|---:|---:|---:|---:|---:|---:|
| 575 | 575 | 0 | 0 | 0 | 463 | 2.468570448055374e-08 |

## Timing and price evolution of multi-fill orders

- duration seconds: {'count': 16, 'p50': 0.5, 'p90': 6.5, 'p95': 25.5, 'max': 81.0}
- absolute price change: {'count': 16, 'p50': 0.0, 'p90': 7.416126657222577e-08, 'p95': 7.76707875099758e-08, 'max': 8.411546342790288e-08}

## Interpretation limits

- The public event stream reveals partial fills by order hash, but not order submission, cancellation, or queue position.
- A target-signed takerOrder is included in target order aggregation; a target taking against another maker is not a target order hash.
- Event maker/taker topics alone overstate maker orders: exchange-as-taker identifies a target takerOrder.
- Price integrity compares the on-chain amount ratio with the target activity fill price.
- This audit is descriptive and does not estimate PnL or change production from NO-GO.
