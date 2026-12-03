# Stage U Forward — 2026-11-04 Inventory Context

- **Status:** `DATA_BLOCKED`; this is an early forward sample, not a completed
  holdout.
- **Production:** **NO-GO**.
- **Reproducer:** `scripts/target_inventory_forward_context.py`
- **Tests:** `scripts/test_target_inventory_forward_context.py`
- **Package:** `stage_u_forward_inventory_context_2026-11-04/`
- **Frozen signals:** `stage_t_forward_2026-11-04/selected_signals.jsonl`
- **Verified-only outcomes:** `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/VERIFIED_OUTCOMES.json`

## What was tested

The frozen 244 forward Stage-T signals and their existing 82 fills were replayed
without changing signals, fills, prices, depth, or gates. The Stage-U inventory
ledger was rebuilt causally from:

- the 2026-10-24 opening position snapshot;
- target activity through the 2026-11-04 capture end;
- 386 conversion transactions decoded from calldata;
- 887 required transaction positions ordered by `(blockNumber, transactionIndex)`;
- the verified-only forward settlement map.

The analysis then attributes the already-simulated fills to the target's
pre-signal inventory context. It does not re-simulate context subsets with freed
depth and it does not add a production gate.

## Data audit

| check | result |
|---|---:|
| signals | 244 |
| events | 60 |
| activity rows | 7,769 |
| conversion rows | 386 |
| decoded conversions | 386 / 386 |
| missing conversion transactions | 0 |
| required chain positions | 887 / 887 |
| missing chain positions | 0 |
| complete inventory events | 60 / 60 |
| ledger errors | 0 |
| unapplied rows | 0 |
| incomplete/ambiguous signal contexts | 0 / 0 |
| full reproduction of frozen fills | exact, 0 differences |

The analyzer now fails closed if any required chain position is missing; it does
not publish a result with an incomplete ledger. This guard is covered by
`test_analyze_fails_closed_when_chain_positions_are_missing`.

## Full forward result

| metric | value |
|---|---:|
| requests | 244 |
| matched requests | 227 |
| request coverage | 93.03% |
| fills | 82 |
| shares | 1,043.704208 |
| buy cost | $55.433827 |
| net worst | **-$39.433827** |
| net best | **+$698.580887** |
| unit edge (worst) | -3.7783c/share |
| settlement coverage | **25.64% (10/39)** |
| unresolved conditions | 29 |
| verdict | **DATA_BLOCKED** |

`net worst` treats unresolved inventory at zero payout. It is not a final loss
estimate; `net best` is not expected profit. The unresolved tail dominates this
early sample.

## Inventory context (fee=0)

| context | requests | fills | shares | net worst | unit | coverage | CI95 net | positive / negative events | leave-top5 |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| `PRIOR_YES_ONLY` | 158 | 62 | 814.69 | **-$40.50** | -4.97c | 26.7% | [-1.68, -0.45] | 0 / 24 | -$40.50 |
| `BOTH_SIDES` | 62 | 13 | 99.44 | **-$7.22** | -7.26c | 14.3% | [-0.73, -0.10] | 0 / 7 | -$7.22 |
| `PRIOR_NO_ONLY` | 16 | 4 | 41.24 | +$11.38 | +27.60c | 33.3% | [-0.42, +3.71] | 1 / 2 | -$2.22 |
| `NO_OBSERVED_INVENTORY` | 8 | 3 | 88.33 | -$3.09 | -3.50c | 33.3% | [-1.12, +0.00] | 0 / 2 | -$3.09 |

The four context fills sum exactly to the frozen 82 fills and 1,043.704208
shares. The largest bucket is still `PRIOR_YES_ONLY`, but in this early sample it
is negative and has no positive settled events. `PRIOR_NO_ONLY` is the only
positive bucket, but it has four fills, one positive event, 100% top-event
concentration, and leave-top5 **-$2.22**; it is not evidence of a promotable
completion edge.

## Prior observed BUY context (fee=0)

| context | requests | fills | net worst | unit | coverage | positive / negative events |
|---|---:|---:|---:|---:|---:|---:|
| `PRIOR_YES_BUY` | 107 | 45 | -$27.29 | -4.40c | 23.8% | 0 / 18 |
| `BOTH_PRIOR_BUYS` | 105 | 26 | -$12.09 | -5.26c | 18.8% | 1 / 15 |
| `NO_PRIOR_BUY` | 25 | 10 | -$6.93 | -3.73c | 40.0% | 0 / 9 |
| `PRIOR_NO_BUY` | 7 | 1 | +$6.88 | +86.00c | 100.0% | 1 / 0 |

This lower-bound view agrees with the token-balance ledger: the early forward
sample does not support promoting the historical YES add-on result.

## Fee stress

| fee/share | net worst | net best | unit edge | coverage |
|---:|---:|---:|---:|---:|
| $0.000 | -$39.43 | +$698.58 | -3.78c | 25.64% |
| $0.005 | -$44.65 | +$693.36 | -4.28c | 25.64% |
| $0.010 | -$49.87 | +$688.14 | -4.78c | 25.64% |

## Interpretation

1. The forward sample is too small and too unresolved to accept or reject the
   historical inventory-context hypothesis.
2. `PRIOR_YES_ONLY` and `BOTH_SIDES` are negative in this early slice; the
   historical Stage-U positive add-on result is not reproduced forward yet.
3. `PRIOR_NO_ONLY` is too concentrated and too small to support a completion
   gate.
4. No production gate, parameter, paper arm, or live order was changed.
5. The sample remains `DATA_BLOCKED` until settlement coverage reaches 95% and
   fills reach at least 100 under the existing gates.

Production remains **NO-GO / no real money / no leverage**.

## Resolution attribution

See `STAGE_U_RESOLUTION_ATTRIBUTION_RESULT.md`. Of the 82 forward fills, 22
are resolved and 60 are unresolved. Resolved PnL is **+$3.31**, but one Jeddah
event contributes **+$13.60** and all other resolved events sum to **-$10.29**.
The forward resolved-only event CI is **[-$2.51, +$5.16]**. This remains
`DATA_BLOCKED` and does not support adding a gate.

