# Stage-T Forward Settlement Refresh — 2026-11-06

- **Status:** `DATA_BLOCKED`; production **NO-GO**.
- **Frozen signals:** 244 requests from `stage_t_forward_2026-11-04/`.
- **Signal parameters changed:** none.
- **New outcomes selected by strategy outcome:** none.
- **Refresh artifact:** `stage_t_forward_settlement_refresh_frozen_signals_2026-11-06T0052Z/`
- **Attribution artifact:** `stage_u_forward_resolution_attribution_2026-11-06T0052Z/`
- **Orders submitted:** **0**.

## 1. Settlement progress

The previous refresh covered **10 / 39** traded conditions. A targeted official
CLOB pass over the 26 unresolved conditions added **19** definite outcomes,
bringing the frozen forward sample to:

| metric | result |
|---|---:|
| traded conditions | **39** |
| resolved conditions | **32** |
| coverage | **82.05%** |
| unresolved conditions | **7** |
| requests | **244** |
| fills | **82** |
| shares | **1,043.704208** |

The remaining unresolved conditions are six November-6 events plus one
November-5 Sao Paulo condition. They are not assigned outcomes.

## 2. Frozen forward economics

| metric | result |
|---|---:|
| buy cost | **$55.4338** |
| net worst | **-$24.4338** |
| net best | **+$369.4095** |
| full-net unit | **-2.341c/share** |
| unresolved cost | **$23.8260** |
| unresolved cost fraction | **42.98%** |
| unresolved maximum payout | **$393.8433** |

The full worst-case is still negative and the best case is a large unresolved
tail. The result remains `DATA_BLOCKED`, not a completed forward test.

## 3. Resolved-only result

The attribution runs the frozen 244 requests and splits every fill by verified
resolution state:

| metric | result |
|---|---:|
| resolved fills | **62 / 82** |
| resolved shares | **649.8609** |
| resolved cost | **$31.6079** |
| resolved PnL | **-$0.6079** |
| resolved-only unit | **-0.09c/share** |
| resolved conditions | **32** |
| wins / losses | **2 / 30** |
| resolved event CI95 | **[-$1.2948, +$1.7958]** |
| unresolved fills | **20** |
| unresolved cost | **$23.8260** |

The two positive events are Jeddah +$13.60 and Toronto +$14.49. There are
**25 negative events** and only **2 positive events**. The top-1 positive event
is 51.58% of positive PnL; removing the top five positive contributions leaves
**-$28.70**. This is not a diversified edge.

## 4. Inventory context

| context | resolved fills | resolved PnL | resolved unit | unresolved cost |
|---|---:|---:|---:|---:|
| `PRIOR_YES_ONLY` | 45 | **-$20.25** | -4.03c | $20.25 |
| `BOTH_SIDES` | 13 | **+$7.78** | +7.82c | $0.00 |
| `PRIOR_NO_ONLY` | 3 | **+$12.58** | +37.85c | $1.20 |
| `NO_OBSERVED_INVENTORY` | 1 | -$0.72 | -4.80c | $2.37 |

The discovery-side `PRIOR_YES_ONLY` branch is the largest forward loser. The
small `BOTH_SIDES` and `PRIOR_NO_ONLY` cells are positive but far too small and
concentrated to promote. No inventory-context filter is added.

## 5. Audit and reproduction

- frozen refresh status: `result_matches=true`;
- independent Stage-T audit: **14 / 14 checks, ok=true**;
- attribution reproduction: **9 / 9 checks, all_checks_pass=true**;
- independent attribution recomputation: **24 / 24 checks, ok=true**;
- full attribution reproduction fields match the frozen summary;
- select-only replay: **0 merge, 0 conversion** in copy PnL;
- no orders and no live-account signatures.

The 100-fill gate is **not** being used to hide the result: the study is also
evaluated on all 82 fills and all 62 resolved fills. The sample remains blocked
only because 7 traded conditions have no definite outcome and the unresolved
tail dominates the worst/best range.

## 6. Conclusions

### Supported

1. The frozen forward branch has not shown stable positive economics.
2. Resolved-only PnL is approximately zero before the small extra cost of copy
   execution and becomes negative when the top tail events are removed.
3. The discovery-side `PRIOR_YES_ONLY` context is negative in this forward
   slice.
4. The unresolved tail can change the sign, so the full forward sample is not
   yet a final rejection.

### Not supported

- that the branch is profitable;
- that a new filter or tighter gate should be added after seeing these
  outcomes;
- that the small positive `BOTH_SIDES` or `PRIOR_NO_ONLY` cells are durable;
- any live or production authorization.

## 7. Decision

Keep the Stage-T forward result **DATA_BLOCKED** until the remaining seven
conditions resolve. Do not tune the frozen signal, delay, slippage, side, size,
or inventory rule on this partial sample. The current evidence is closer to
break-even/tail dependence than to a durable target-replication edge.

Production remains **NO-GO / no real money / no leverage**.
