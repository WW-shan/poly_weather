# Stage DP — Conversion Cost Basis and Inventory Reconciliation

**Status:** descriptive offline analysis complete  
**Production:** NO-GO  
**Orders / signatures / credential reads:** 0 / 0 / 0  
**PnL / settlement outcome used:** No / No

## Question

Can the target's decoded NegRisk CONVERSION rows be replayed into a transparent
average-cost basis for the burned NO shares and the minted YES shares, and does
the replay's final inventory reconcile with the already-frozen Stage CJ ledger?

This is an accounting and reconciliation question. It is not a behavior,
strategy, PnL, execution or live-readiness test.

## Hypothesis

**H-086**: a deterministic replay of public Stage CJ activity rows plus decoded
on-chain conversions can produce a complete cost basis for every conversion and
match the Stage CJ ledger's final per-condition YES/NO balances.

## Data slice

- Stage CJ cohort: 176 weather events, 16,058 activity rows.
- Decoded conversions: 1,021 CONVERSION transactions.
- Gamma metadata: 176/176 events present.
- Ledger comparison: `LEDGER_EVENTS.jsonl` final balances.

This is the same Stage CJ cohort already used by H-021/H-071/H-080. It is a
post-outcome sensitivity/accounting layer, **not** independent confirmation.

## Method

For each event, replay rows in `(timestamp, tx, type, condition, asset, side)`
order:

- BUY adds `size` shares at `usdcSize` (or `size * price` when missing);
- SELL removes shares at the current average cost;
- MERGE removes equal YES/NO shares at their average costs;
- REDEEM removes the redeemed outcome shares at their average cost;
- CONVERSION burns `amount` NO on each decoded bit at average cost, mints
  `amount` YES on every complement, and uses the decoder's true `cash` value.

Minted YES cost is allocated as:

```text
net_cost = burned_no_cost_basis - cash_returned
unit_cost = net_cost / minted_yes_shares
allocated_yes_cost = max(0, net_cost)
gain_at_conversion = max(0, -net_cost)
```

Missing NO inventory, missing decoded conversion, missing metadata or missing
cash yields `DATA_INCOMPLETE` for that conversion; it is never coerced to zero.

## Gates

1. All 1,021 conversions have decoded on-chain facts.
2. All 176 events have Gamma metadata.
3. Zero conversions are `DATA_INCOMPLETE`.
4. Replayed final inventory matches the Stage CJ ledger for all 176 events.
5. Focused and full test suites pass.
6. No PnL or settlement outcome is read.

## Prohibitions

- No live order, signature or credential read.
- No PnL, settlement winner, fee, slippage or strategy claim.
- No inference from public `avgPrice`; the replay uses activity cost only.
- No claim that this proves live/paper cost-basis parity.

## Outputs

- `CONVERSION_COST_BASIS.jsonl` — one row per conversion.
- `EVENT_INVENTORY.jsonl` — per-event final replay inventory.
- `INVENTORY_RECONCILIATION.json` — replay vs Stage CJ ledger.
- `SUMMARY.json` — aggregate descriptive metrics.
