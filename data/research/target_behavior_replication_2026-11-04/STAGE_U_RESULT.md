# Stage U — Causal Target Inventory Context

- **Date:** 2026-11-05
- **Status:** exploratory descriptive context; no new production gate.
- **Production:** **NO-GO**.
- **Reproducer:** `scripts/target_inventory_context.py`
- **Tests:** `scripts/test_target_inventory_context.py`,
  `scripts/test_target_conversions.py`,
  `scripts/test_conversion_inventory_ledger.py`
- **Current output:** `stage_u_inventory_ledger_2026-10-27_11-03/`

## 1. Question

The prior Stage-T inventory check only knew whether a prior same/opposite BUY
appeared in the 10/25–11/03 activity capture. It did not reconstruct token
balances. Stage U asks:

> At the frozen Stage-T signal timestamp, was the target buying a first leg,
> adding to an existing YES position, completing against NO inventory, or
> buying with both sides already present?

This is a behavioral attribution question. It is not a new strategy, threshold,
or gate.

## 2. Data boundary

| input | result |
|---|---:|
| signal window | 2026-10-27..11-03 UTC |
| Stage-T signals / events | 2,108 / 382 |
| opening snapshot | last complete 21,998-row open snapshot |
| opening snapshot UTC | 2026-10-24T15:59:04.893131Z |
| opening rows for signal conditions | **0** |
| activity rows used | **56,712** |
| TRADE / CONVERSION / MERGE / REDEEM | 41,887 / 2,544 / 11,541 / 740 |
| decoded conversion calldata | **2,544 / 2,544** |
| missing conversion tx | **0** |
| required chain positions | **7,214** |
| missing chain positions | **0** |
| complete inventory events | **382 / 382** |
| ledger errors | **0** |
| unapplied activity rows | **0** |

The two 10/24 activity gaps after the snapshot were captured separately:
`activity_supplement_pre1730.jsonl` and `activity_supplement_pre2200.jsonl`.
The 10/25–11/03 daily windows were de-duplicated with the older 10/24/25
windows.

## 3. Context definition

Activity is replayed in chronological order. A signal sees only activity
strictly before its signal time. Same-second transactions are ordered by
`(blockNumber, transactionIndex)` when the order can affect inventory. Pure
BUY groups and pure REDEEM/MERGE groups are additive. Mixed groups without
chain order are rejected, not guessed.

| context | meaning |
|---|---|
| `NO_OBSERVED_INVENTORY` | complete ledger; zero YES and zero NO before signal |
| `PRIOR_YES_ONLY` | only YES inventory existed |
| `PRIOR_NO_ONLY` | only NO inventory existed; completion-leg candidate |
| `BOTH_SIDES` | both YES and NO inventory existed |
| `AMBIGUOUS_AT_SIGNAL` | signal-second ordering unresolved |
| `INCOMPLETE_LEDGER` | prior action missing/unorderable |

Stage U produced **0** `AMBIGUOUS_AT_SIGNAL` and **0** `INCOMPLETE_LEDGER`
signals.

## 4. Copy PnL by inventory context

The copy simulation is the frozen Stage-T select-only simulation. All 2,108
requests are simulated together first, so displayed depth is shared before
context attribution. Context subsets are not re-simulated with freed depth.

| context | requests | fills | shares | net | unit | coverage | CI95 net | verdict |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `PRIOR_YES_ONLY` | 1,388 | 281 | 3,749.68 | **+$187.74** | **+5.01c** | 95.0% | [-$0.11, +$1.47] | exploratory, not promotable |
| `BOTH_SIDES` | 376 | 72 | 1,034.97 | **+$98.67** | **+9.53c** | 100.0% | [-$0.28, +$2.49] | DATA_BLOCKED |
| `PRIOR_NO_ONLY` | 154 | 22 | 273.07 | +$13.61 | +4.98c | 94.7% | [-$0.17, +$0.52] | DATA_BLOCKED |
| `NO_OBSERVED_INVENTORY` | 190 | 23 | 219.57 | +$5.33 | +2.43c | 91.3% | [-$0.09, +$0.20] | DATA_BLOCKED |

Concentration:

- `PRIOR_YES_ONLY`: 12 positive / 112 negative events; top5 share 80.8%;
  leave-top5 **-$77.81**.
- `BOTH_SIDES`: 4 positive / 28 negative events; top5 share 100.0%;
  leave-top5 **-$40.23**.
- `PRIOR_NO_ONLY`: 3 positive / 15 negative events; leave-top1 **-$5.81**.
- `NO_OBSERVED_INVENTORY`: 3 positive / 18 negative events; leave-top1
  **-$0.83**.

The largest net contributor is **PRIOR_YES_ONLY** (adding to an existing YES
position), not the completion leg. `BOTH_SIDES` has the highest unit edge but
only 72 fills, four positive events, and a CI crossing zero. `PRIOR_NO_ONLY`
is small and its coverage is below 95%.

## 5. Prior observed BUY cross-check

| context | requests | fills | net | unit | coverage | CI95 net |
|---|---:|---:|---:|---:|---:|---|
| `PRIOR_YES_BUY` | 816 | 179 | +$175.09 | +6.72c | 95.6% | [-$0.10, +$1.89] |
| `BOTH_PRIOR_BUYS` | 908 | 160 | +$114.42 | +5.83c | 95.1% | [-$0.25, +$1.52] |
| `PRIOR_NO_BUY` | 123 | 18 | +$11.90 | +4.71c | 88.9% | [-$0.17, +$0.56] |
| `NO_PRIOR_BUY` | 261 | 41 | +$3.94 | +0.86c | 90.2% | [-$0.09, +$0.16] |

The lower-bound prior-buy view agrees with the token-balance ledger: the
positive result is not purely a completion-leg artifact. It does not replace
the full ledger.

## 6. Conversion context

| context | requests | fills | net | unit | coverage | CI95 net |
|---|---:|---:|---:|---:|---:|---|
| `PRIOR_CONVERSION` | 1,673 | 348 | +$276.08 | +5.77c | 95.9% | [+$0.01, +$1.89] |
| `NO_PRIOR_CONVERSION` | 435 | 50 | +$29.27 | +5.97c | 91.7% | [-$0.17, +$0.66] |

`PRIOR_CONVERSION` is broad (1,673 / 2,108) and its CI is above zero, but it
has 16 positive / 127 negative events, top1 18.5%, leave-top1 **+$192.26**,
and leave-top5 **-$29.46**. It is not a new gate.

## 7. Full reproduction and fee stress

Stage U reproduces the Stage-T primary exactly:

| metric | Stage U | Stage T |
|---|---:|---:|
| requests | 2,108 | 2,108 |
| fills | 398 | 398 |
| shares | 5,277.295429 | 5,277.295429 |
| buy cost | $257.493343 | $257.493343 |
| net | **+$305.349346** | **+$305.349346** |
| unit | +5.7861c | +5.7861c |
| coverage | 95.0% | 95.0% |
| CI95 | [+$0.0205, +$1.6953] | [+$0.0205, +$1.6953] |

Fee stress for the context subsets is recorded in
`stage_u_inventory_ledger_2026-10-27_11-03/INVENTORY_CONTEXT.json`. All context
CIs still cross zero at 0.5c and 1c per share.

## 8. Data audit

- Gamma metadata is authoritative for conversion bits. Stage-T `markets.idx`
  has **258 drift rows** because Gamma later added buckets; all Stage-T
  conditionIds are present in Gamma. The drift is recorded and is not used for
  conversion decoding.
- Conversion calldata: 2,544/2,544 decoded; 0 missing transactions; 0
  market-id, bit-range, metadata, or cash-formula mismatches.
- API `usdcSize` equals decoded true conversion cash for all 2,544 rows in this
  sample; the historical undercount warning does not apply to this capture.
- Opening snapshot: 21,998 rows, 0 duplicate assets, 0 negative sizes, target
  wallet only, and zero opening rows for all signal conditions.
- Same-second ordering: 7,214 required tx positions captured; 0 missing.
- The Stage-T copy simulation remains select-only: 0 merges and 0 conversions
  in the copy PnL.

## 9. Interpretation and next work

1. The cheap-YES copy is primarily an **add-on to existing YES inventory**,
   not a completion leg.
2. The completion-leg subset (`PRIOR_NO_ONLY`) is too small and its coverage is
   below the existing 95% gate.
3. `BOTH_SIDES` is the most interesting forward hypothesis by unit edge, but
   72 fills, four positive events, and a CI crossing zero make it
   non-promotable.
4. No gate is added. The next valid test is a forward-only context replay using
   the frozen 2026-11-04 Stage-T signals and strict verified settlement.
5. Production remains **NO-GO**.

## 10. Forward-only context replay (2026-11-04)

See `STAGE_U_FORWARD_RESULT.md`. The frozen 244 forward signals reproduce the
verified-only 82 fills / 1,043.704208 shares exactly, with complete ledger and
chain-position coverage. The sample remains **DATA_BLOCKED**: settlement
coverage is 25.64% (10/39) and fills are below 100. `PRIOR_YES_ONLY` and
`BOTH_SIDES` are negative in this early slice; `PRIOR_NO_ONLY` is positive but
only four fills with 100% top-event concentration. No gate was added.

