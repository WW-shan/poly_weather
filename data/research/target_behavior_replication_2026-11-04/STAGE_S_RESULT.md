# Stage S — maker-only target-price passive quote

- **Date:** 2026-11-05
- **Status:** post-hoc role attribution; not a live strategy.
- **Verdict:** **REJECTED** for maker, taker, and all-signal scenarios.
- **Production:** NO-GO.
- **Reproducer:** `scripts/target_maker_role_quote_oos.py`
- **Tests:** `scripts/test_target_maker_role_quote_oos.py`,
  `scripts/test_fill_model_prints.py`,
  `scripts/test_target_first_buy_copy_oos.py`

## 1. Protocol

- true first BUY per condition;
- signal must fall inside 2026-10-26..11-03 UTC;
- 30-second delay;
- quote price equals the target observed fill price;
- quote size equals the target observed fill size;
- first causal book at/after execution time, max wait 300s;
- 25% shared-print capture;
- fee 0;
- corrected per-transaction role map;
- inventory scenario applies Stage C MERGE/CONVERSION rules;
- select-only control disables both MERGE and CONVERSION.

The corrected role groups are:

| group | signals |
|---|---:|
| all | 2,176 |
| maker | 1,512 |
| taker | 658 |
| missing | 6 |
| both | 0 |

## 2. Results

### Inventory rules

| scenario | fills | shares | net | unit | request coverage | CI95 net | verdict |
|---|---:|---:|---:|---:|---:|---|---|
| all | 151 | 546.77 | -$3.263 | -0.597c | 62.78% | [-$0.079, +$0.061] | REJECTED |
| maker | 123 | 379.86 | -$1.512 | -0.398c | 62.37% | [-$0.066, +$0.055] | REJECTED |
| taker | 28 | 166.91 | -$1.751 | -1.049c | 63.37% | [-$0.070, +$0.058] | REJECTED |
| missing | 0 | 0.00 | $0.000 | n/a | 100% | [0, 0] | DATA_BLOCKED |

### Select-only control

The select-only results are **identical** to the inventory results for every
group. The Stage C replay recorded:

- MERGE shares: **0**;
- conversion count: **0**;
- conversion cash: **none recorded** (the aggregate emits null when no
  conversion occurs).

Therefore the negative result is not caused by MERGE/CONVERSION. It is an
adverse-selection/fill-probability result in the post-signal passive quote
itself.

## 3. Memory audit

The first implementation loaded all 1.31M prints and collected 862k repeated
`universe_hist` rows before deduplicating. Peak RSS was **3.41 GB**. The
optimized path:

1. filters prints to the 4,350 assets belonging to the 2,176 signal conditions;
2. filters prints to the replay time window;
3. deduplicates `(event, bucket)` history rows while streaming;
4. preserves strict malformed-row validation and the existing source-authority
   dedupe semantics.

Post-fix peak RSS is **1.09 GB**, while the result JSON is byte-identical
(SHA-256 `60d596875e9d7b80a366edf720831fedc5efcdd509aa811960618474abae990d`).
This removes the earlier OOM risk from the Stage S path without changing the
research conclusion.

## 4. Decision

**Stage S REJECTED.** The maker-only target-price branch does not survive the
frozen 30-second post-signal execution test. Do not tune the delay, quote
price, fill fraction, or sample on this result. The select-only control rules
out MERGE/CONVERSION as the explanation.

## 5. Artifacts

- `stage_s_maker_role_quote_2026-10-26_11-03/README.md`
- `stage_s_maker_role_quote_2026-10-26_11-03/result.json`
- `scripts/target_maker_role_quote_oos.py`
- `scripts/test_target_maker_role_quote_oos.py`
