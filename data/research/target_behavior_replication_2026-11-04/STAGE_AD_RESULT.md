# Stage AD — Pre-Signal Book Copyability

- **Date:** 2026-11-05
- **Status:** `DESCRIPTIVE_DIAGNOSTIC_ONLY`; production **NO-GO**.
- **Promotion authority:** none.
- **Protocol:** `STAGE_AD_PREBOOK_COPYABILITY_PROTOCOL.md`
- **Artifact:** `stage_ad_prebook_copyability_2026-10-14_11-03/`
- **Reproducer:** `scripts/target_prebook_copyability.py`
- **Independent audit:** `scripts/audit_target_prebook_copyability.py`
- **Audit result:** `AUDIT.json`, **195 aggregate checks + 206,426 row checks,
  0 failed**.

## 1. Question

For the exact Stage AA/AB unfiltered taker cheap-YES requests, can the latest
book observable **before** the target signal distinguish requests that later
remain copyable after 5 seconds?

This is not a strategy search. It adds no gate, threshold, model, selected
subset, MERGE, or CONVERSION alpha.

## 2. Fixed data

| window | signals | pre-book available | missing | copy-filled requests | copy fills | copy shares |
|---|---:|---:|---:|---:|---:|---:|
| early 10/14–10/26 | 4,649 | 3,553 (76.4%) | 1,096 | 810 | 810 | 10,428.31 |
| late 10/27–11/03 | 3,548 | 2,335 (65.8%) | 1,213 | 692 | 692 | 9,474.44 |

The pre-book is the latest normal book row at or before `signal_ts`, with a
maximum age of 300s. An empty-book tombstone means missing and never falls
through to an older quote. No future row is used.

Labels are the frozen Stage AC 5s copy strata: `COPY_FILLED_REQUEST`,
`BOOK_MATCHED_UNFILLED`, and `NO_POST_BOOK`.

## 3. Data-accuracy correction

The first Stage AD run exposed a tombstone-age contamination bug:

- `extract_prebook_features()` correctly set every pre-book feature to missing
  when the latest observed row was an empty-book tombstone;
- the final row assembly then overwrote `pre_book_age` with the raw tombstone
  age;
- this polluted the feature distribution with ages up to **93,046s**, even
  though the usable-book cutoff is 300s.

A row-level regression test was added, the assembly was fixed so missing books
keep an explicit null age, and Stage AD was regenerated. The corrected
`pre_book_age` feature contains **3,553 / 2,335** usable observations only, with
zero missingness violations. The previous `pre_book_age` ranking was an
artifact and is discarded.

## 4. Replicated associations with copyability

| feature | early SMD | late SMD | early AUC | late AUC | early rho | late rho |
|---|---:|---:|---:|---:|---:|---:|
| `target_size` | +0.346 | +0.534 | 0.599 | 0.646 | +0.116 | +0.178 |
| `pre_yes_ask` | -0.346 | -0.458 | 0.369 | 0.314 | -0.176 | -0.268 |
| `pre_yes_mid` | -0.332 | -0.446 | 0.371 | 0.318 | -0.173 | -0.262 |
| `pre_yes_bid` | -0.313 | -0.429 | 0.376 | 0.333 | -0.165 | -0.238 |
| `pre_spread` | -0.260 | -0.302 | 0.418 | 0.397 | -0.114 | -0.152 |
| `signal_price_gap_to_pre_ask` | +0.224 | +0.140 | 0.543 | 0.527 | +0.067 | +0.042 |
| `pre_yes_ask_sz` | +0.198 | +0.100 | 0.543 | 0.530 | +0.061 | +0.040 |
| `days_to_event` | -0.150 | -0.103 | 0.464 | 0.474 | -0.050 | -0.037 |

Directionally replicated descriptive pattern:

- larger target requests are more likely to become copy-filled;
- lower pre-signal YES prices and narrower spreads are associated with
  copyability;
- ask depth is directionally positive but weak;
- larger target-size / depth and notional / depth ratios are **not** stable in
  the same direction across windows;
- `pre_book_age` after the fix is **not** a replicated feature
  (SMD `+0.090` early, `-0.001` late; AUC `0.538` / `0.505`).

These are associations with the future copy filled label, not causal effects.
AUC and SMD are descriptive, and no cut point is selected.

## 5. Economics by pre-book availability and copy stratum

| window | group | orders | shares | target net worst | target unit | target coverage |
|---|---|---:|---:|---:|---:|---:|
| early | pre-book available | 3,553 | 48,002.44 | **+$202.01** | +0.42c | 100% |
| early | pre-book missing | 1,096 | 15,005.74 | +$55.86 | +0.37c | 100% |
| early | copy-filled request | 810 | 13,555.33 | **-$277.03** | -2.04c | 100% |
| early | book matched, unfilled | 2,781 | 34,871.06 | +$420.17 | +1.20c | 100% |
| early | no post book | 1,058 | 14,581.79 | +$114.73 | +0.79c | 100% |
| late | pre-book available | 2,335 | 32,488.24 | **+$706.47** | +2.17c | 95.6% |
| late | pre-book missing | 1,213 | 17,243.09 | **-$235.61** | -1.37c | 88.6% |
| late | copy-filled request | 692 | 13,067.46 | +$316.86 | +2.42c | 95.1% |
| late | book matched, unfilled | 1,645 | 19,477.28 | +$225.31 | +1.16c | 95.1% |
| late | no post book | 1,211 | 17,186.59 | -$71.31 | -0.41c | 88.8% |

Pre-book availability alone is **not** a usable signal: in the early window,
the target is still strongly negative on the subset that actually becomes
copy-filled. In the late window it is positive, but the sign is not stable
across windows and the target-full CIs remain tail-sensitive.

## 6. Decision

- Do **not** add a price, spread, size, depth, age, or pre-book-availability
  gate.
- Do **not** promote a `target_size` filter: its association is real in this
  sample but has no out-of-sample or execution authority.
- The copyability problem remains a selection problem, not a threshold problem.
- The next technical direction is **pre-inclusion transaction/order
  observation**: target order submission, cancellation, replacement,
  pre-inclusion queue state, or earlier mempool/order-flow evidence. Another
  cheap-YES price or size sweep is not justified by Stage AD.

Production remains **NO-GO / no real money / no leverage**.
