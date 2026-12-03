# Stage P — True First-Buy History Audit

- **Date:** 2026-11-05
- **Status:** post-hoc history-completeness audit and execution rerun.
- **Verdict:** left truncation exists, but removing it does not rescue either
  the taker-copy or maker-only branches.
- **Production:** NO-GO.
- **Reproducer:** `scripts/target_first_buy_copy_oos.py`
- **Tests:** `scripts/test_target_first_buy_copy_oos.py`

## 1. Question

Stage L's "first buy" was the first BUY observed in the supplied activity
window. It did not include earlier local activity captures. Does that left
truncation materially change the sample or the conclusion?

## 2. History audit

The audit scans all local `data/activity_windows/*.jsonl` captures plus the
target live activity files, but still limits event dates to 2026-10-26..11-03
and requires the true first signal to fall inside that sample window.

| metric | value |
|---|---:|
| window-first conditions | 2,506 |
| conditions with an earlier observed BUY | **330** |
| true first signals inside the sample window | **2,176** |
| true first signals outside the sample window | **330** |

The affected conditions are concentrated at the start of the sample:

- 2026-10-26: 156 / 162 window-first conditions had earlier observed buys;
- 2026-10-27: 174 / 278 had earlier observed buys;
- 2026-10-28..11-03: zero affected.

The activity captures are not a continuous exchange ledger; a gap can still
hide an earlier fill. The result is therefore "first observed in local
history," not an absolute first trade claim.

## 3. Execution rerun

Frozen execution model:

- true first signal only;
- signal must be inside 2026-10-26..11-03 UTC;
- delay 30s;
- first causal book at/after execution time, max wait 300s;
- ask + 1 tick, visible depth, max adverse slippage 1c;
- zero base fee;
- Stage C inventory rules;
- strict settlement.

| scenario | fills | events | shares | net | unit | request coverage | CI95 net |
|---|---:|---:|---:|---:|---:|---:|---|
| with inventory rules | 316 | 460 | 2,040.23 | **-$29.27** | **-1.43c** | 62.8% | [-$0.207, +$0.087] |
| select-only control | 316 | 460 | 2,040.23 | **-$29.27** | **-1.43c** | 62.8% | [-$0.207, +$0.087] |

The select-only control has the same result, so MERGE/CONVERSION does not
rescue the negative execution result.

For comparison, the old Stage L causal first-after result was -$30.87 on 380
fills and 2,403.62 shares. Removing left-truncated signals changes the sample
but not the sign.

## 4. Corrected role attribution

The corrected on-chain role map gives 1,512 maker, 658 taker, and 6 missing
true-first signals. Applying the same frozen taker-copy model by role gives:

| role | fills | shares | net | unit | request coverage | CI95 net | verdict |
|---|---:|---:|---:|---:|---:|---|---|
| maker-only | 207 | 981.06 | -$4.678 | -0.477c | 62.37% | [-$0.120, +$0.093] | REJECTED |
| taker-only | 107 | 1,054.14 | -$24.935 | -2.365c | 63.37% | [-$0.219, +$0.066] | REJECTED |

The taker branch is much worse per share. Both branches are negative, so the
result is not a role-labeling artifact.

## 5. Decision

**Stage P REJECTED.** The target's first BUY remains an exogenous fill event,
not a taker signal. The true-first history correction is retained in the
backtest code and in the manifest, but no new strategy is promoted.

## 6. Artifacts

- `stage_p_true_first_buy_copy_2026-10-26_11-03/README.md`
- `stage_p_true_first_buy_copy_2026-10-26_11-03/result.json`
- `stage_p_role_attribution_2026-10-26_11-03/maker/`
- `stage_p_role_attribution_2026-10-26_11-03/taker/`
- `scripts/target_first_buy_copy_oos.py`
- `scripts/test_target_first_buy_copy_oos.py`
