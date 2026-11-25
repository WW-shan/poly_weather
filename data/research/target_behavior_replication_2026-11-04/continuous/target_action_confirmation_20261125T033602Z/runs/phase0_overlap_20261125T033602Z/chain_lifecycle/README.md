# Target Order Lifecycle Audit — Public On-Chain Fills

- target: `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- sample: 2026-11-24..2026-11-25
- block range: 97901968..97909354
- activity rows: 741
- sample-mapped fills: 786
- discarded unmapped logs: 191
- target-owned orders: 723
- target maker / taker orders: 523 / 200
- production: **NO-GO**

## Lifecycle

| metric | value |
|---|---:|
| fills | 786 |
| target-order fills | 739 |
| maker-order fills | 539 |
| taker-order fills | 200 |
| counterparty taker fills (not target order hashes) | 47 |
| target-owned orders | 723 |
| multi-fill orders | 16 |
| multi-transaction orders | 16 |
| same-price multi-fill orders | 9 |
| unmapped fills | 0 |

## Price integrity

| mapped fills | per-fill matched | per-fill mismatch | VWAP-resolved | unresolved | tx/side VWAP groups matched | max abs delta |
|---:|---:|---:|---:|---:|---:|---:|
| 786 | 786 | 0 | 0 | 0 | 637 | 4.993516711238044e-11 |

## Timing and price evolution of multi-fill orders

- duration seconds: {'count': 16, 'p50': 0.0, 'p90': 24.0, 'p95': 31.0, 'max': 31.0}
- absolute price change: {'count': 16, 'p50': 0.0, 'p90': 1.4796047237419785e-07, 'p95': 2.3310061578185604e-07, 'max': 4.716026105189286e-07}

## Interpretation limits

- The public event stream reveals partial fills by order hash, but not order submission, cancellation, or queue position.
- A target-signed takerOrder is included in target order aggregation; a target taking against another maker is not a target order hash.
- Event maker/taker topics alone overstate maker orders: exchange-as-taker identifies a target takerOrder.
- Price integrity compares the on-chain amount ratio with the target activity fill price.
- This audit is descriptive and does not estimate PnL or change production from NO-GO.
