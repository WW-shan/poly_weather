# Stage-T Pooled Forward Settlement Refresh — 2026-11-06

- **Status:** `DATA_BLOCKED`; production **NO-GO**.
- **Frozen source:** `stage_t_forward_pooled_2026-11-04_11-05/`.
- **Prereg:** `stage_t_forward_pooled_2026-11-04_11-05/PREREG.json`.
- **Refresh artifact:** `stage_t_forward_pooled_settlement_refresh_2026-11-06T0100Z/`.
- **Attribution artifact:** `stage_t_forward_pooled_resolution_attribution_2026-11-06T0100Z/`.
- **Signal parameters changed:** none.
- **Orders submitted:** **0**.

## 1. Sample boundary

The preregistered pooled window is 2026-11-04 through 2026-11-05T01:20Z. The
current official-CLOB settlement refresh resolves **33 / 41** traded
conditions, leaving eight unresolved:

- six November-6 conditions;
- one Sao Paulo November-5 condition;
- one NYC November-5 condition.

| metric | result |
|---|---:|
| requests | **280** |
| request coverage | **93.57%** |
| fills | **92** |
| shares | **1,155.374208** |
| buy cost | **$61.1302** |
| settlement coverage | **33 / 41 = 80.49%** |
| net worst | **-$30.1302** |
| net best | **+$428.6132** |
| full-net unit | **-2.608c/share** |

The sample is still `DATA_BLOCKED`, and the unresolved tail dominates the
worst/best range.

## 2. Resolved-only attribution

The generic attribution tool re-runs the frozen 280 requests and separates
every copied fill by verified outcome:

| metric | result |
|---|---:|
| resolved fills | **68 / 92** |
| resolved shares | **696.6309** |
| resolved cost | **$33.1099** |
| resolved PnL | **-$2.1099** |
| resolved-only unit | **-0.303c/share** |
| winning / losing fills | **3 / 65** |
| winning / losing conditions | **2 / 31** |
| resolved positive / negative events | **2 / 26** |
| top-1 / top-5 positive event share | **51.58% / 100%** |
| leave-top1 / leave-top5 | **-$16.60 / -$30.20** |

Resolved fills are negative before the unresolved tail. Only two conditions
win; the top five positive events account for all positive event PnL. This is
not a diversified or stable edge.

## 3. Unresolved tail

| metric | result |
|---|---:|
| unresolved fills | **24** |
| unresolved shares | **458.7433** |
| unresolved cost | **$28.0203** |
| unresolved cost fraction | **45.84%** |
| unresolved maximum payout | **$458.7433** |

The unresolved tail can change the sign of the full sample, but the resolved
subset is already slightly negative and highly concentrated. A future tail
win would not turn this into a durable edge without more independent forward
evidence.

## 4. Comparison with the single-day slice

| sample | fills | resolved fills | resolved PnL | resolved unit | net worst | net best |
|---|---:|---:|---:|---:|---:|---:|
| 2026-11-04 single-day | 82 | 62 | -$0.6079 | -0.09c | -$24.4338 | +$369.4095 |
| pooled 11-04..11-05 | 92 | 68 | -$2.1099 | -0.303c | -$30.1302 | +$428.6132 |

The pooled extension does not rescue the branch. It makes the resolved result
slightly more negative and confirms the same tail dependence.

## 5. Audit

- base refresh status: `result_matches=true`;
- independent Stage-T audit: **14 / 14, ok=true**;
- generic attribution tool checks: **9 / 9, all_checks_pass=true**;
- independent pooled attribution audit: **27 / 27, ok=true**;
- source hashes and artifact `SHA256SUMS` recorded;
- no orders, live signatures, merge, conversion, or production credentials.

The 100-fill gate is not being used to hide the result: the study is evaluated
on all 92 fills and all 68 resolved fills. The status remains `DATA_BLOCKED`
because the unresolved tail and sample size are still insufficient for a final
promotion decision, not because a new filter was added.

## 6. Decision

The pooled sample corroborates the single-day negative/tail-dependent result.
Do not tune price, size, delay, slippage, side, inventory, or settlement gates
on this partial sample. Wait for the remaining eight official outcomes only to
complete the record; do not promote the branch if a tail win flips the net.

Production remains **NO-GO / no real money / no leverage**.

## 7. Persistent independent audit

The formerly inline pooled attribution audit is now reproducible through
`scripts/audit_target_forward_resolution_attribution.py`, with focused tests in
`scripts/test_audit_target_forward_resolution_attribution.py`. The canonical
artifact passes **42 / 42** independent checks. This strengthens the audit
chain but does not change the negative economic result or the
**DATA_BLOCKED** status.
