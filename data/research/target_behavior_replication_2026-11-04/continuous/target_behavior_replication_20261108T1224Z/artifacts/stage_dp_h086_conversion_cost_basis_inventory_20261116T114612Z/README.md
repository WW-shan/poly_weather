# Stage DP — Conversion Cost Basis and Inventory Reconciliation

**Verdict:** `CONVERSION_COST_BASIS_DESCRIPTIVE_COMPLETE_INVENTORY_RECONCILED`  
**Production:** **NO-GO**  
**Orders / signatures / credential reads:** 0 / 0 / 0

## Result

- **1,021 / 1,021** decoded conversions complete; **0** `DATA_INCOMPLETE`.
- **176 / 176** events have Gamma metadata.
- Replayed final inventory matches the Stage CJ ledger for **176 / 176** events;
  **0** mismatches, **0** missing events.
- Total burned NO cost basis: **8,999.839884311**.
- Total true cash returned by conversions: **5,997.0892**.
- Total minted YES shares: **52,922.5978**.
- Total net cost allocated to minted YES: **3,002.750684311**.
- Total allocated YES cost after flooring negative-net-cost conversions: **3,004.643394997**.
- Total gain recognized at conversion on negative-net-cost cases: **1.892710686**.
- Weighted unit cost basis: **0.056738535316** per minted YES share.
- **16** conversions have negative net cost; their minted YES cost is floored at
  zero and the residual is recorded as `gain_at_conversion`, not as negative
  inventory cost.

## Boundary

This is descriptive accounting on the already-inspected Stage CJ cohort. It is
not independent confirmation and not PnL. It does not prove live/paper
cost-basis parity: there is still no observed live position/ledger pair
attested by the account API. The public position API's `avgPrice` was not used.
Production remains **NO-GO**.
