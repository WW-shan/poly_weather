# All-Buy On-Chain Role Sample

- **Date:** 2026-11-05
- **Sample:** 2026-10-26..11-03, deterministic even sample of 1,000 target
  BUY transactions.
- **Source:** `target_order_role_audit.py --request-mode all_buys --sample 1000`
  followed by the corrected per-transaction reclassification.
- **Corrected artifact:** `order_role_audit_2026-11-05_corrected/all_buy_sample1000.json`
- **Production:** NO-GO.

## Result

| metric | value |
|---|---:|
| source BUY signals | 47,017 |
| unique transactions | 42,524 |
| sampled transactions | 1,000 |
| receipts received | 1,000 |
| matching transactions | 1,000 |
| target maker transactions | **772** |
| target taker transactions | **228** |
| target both maker/taker transactions | **0** |
| matching OrderFilled events | 1,149 |

## Interpretation

The target's BUY stream is not a pure maker stream. In this deterministic
sample, **77.2%** of transactions were maker and **22.8%** were taker. The
earlier “959 maker / 41 both / 0 pure taker” result was an artifact of treating
the `OrderFilled.maker` topic as the target's order role; target-signed
`takerOrder` events also emit `maker=target`.

This role correction is consistent with the corrected first-buy audit
(1,620 maker / 741 taker in `first_buy_all_complete2`) and with the Stage O
quote topology. The maker and taker branches have different price/execution
behavior and must not be pooled into one maker-only claim.

The sample is a role audit, not an execution PnL test. It does not reveal
submission, cancellation, or queue priority.

## Artifacts

- `order_role_audit_2026-11-05_corrected/all_buy_sample1000.json`
- `order_role_audit_2026-11-05_corrected/all_buy_sample1000.events.jsonl`
