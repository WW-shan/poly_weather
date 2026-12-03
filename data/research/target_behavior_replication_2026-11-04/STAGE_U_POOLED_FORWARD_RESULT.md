# Stage U — Pooled Forward Extension (2026-11-04..2026-11-05T01:20Z)

- **Status:** `DATA_BLOCKED`; production **NO-GO**.
- **Preregistration:** `stage_t_forward_pooled_2026-11-04_11-05/PREREG.json`
- **Prereg SHA-256:** `ba2ba4e0c9e337d3aa3c06ab08d380e81b9df9aebef493274fe4cd9140394c26`
- **Forward result:** `stage_t_forward_pooled_2026-11-04_11-05/result.json`
- **Forward status:** `stage_t_forward_pooled_2026-11-04_11-05/FORWARD_STATUS.json`
- **Independent audit:** `stage_t_forward_pooled_2026-11-04_11-05/AUDIT.json`
- **Canonical lifecycle:** `stage_q_order_lifecycle_pooled_2026-11-04_11-05_fix1/`

## Why this extension exists

The original 2026-11-04 forward slice had only 244 requests / 82 fills, so the
existing `fills >= 100` data-quality gate was structurally impossible for that
single-day sample. Rather than lowering the gate, this extension preregistered
the same frozen protocol on a pooled window:

```text
2026-11-04T00:00:00Z .. 2026-11-05T01:20:00Z
```

The 2026-11-05 activity window was fetched after the preregistration. It
contains **8,633 rows**, has `complete=true`, `cap_hit=false`, and no
cross-page duplicates.

## Pooled result

| metric | value |
|---|---:|
| target taker rows | 1,025 |
| fresh-any taker rows | 629 |
| primary fresh-cheap requests | 280 |
| request coverage | **93.57%** |
| fills | **92** |
| events with fills | 66 |
| shares | 1,155.374208 |
| buy cost | $61.130167 |
| net fee=0 | **-$45.130167** |
| unit fee=0 | **-3.906c/share** |
| fee=.005 net | **-$50.907038** |
| fee=.010 net | **-$56.683909** |
| settlement coverage | **31.71% (13/41)** |
| unresolved cost | $44.467513 |
| verdict | **DATA_BLOCKED** |

The independent audit passes and reconstructs **92 fills / 1,155.374208
shares / $61.130167 cost / $16.00 payout / -$45.130167 net**. The target
selected-order PnL for the same 280 requests is **-$198.377520**, so the copy
does not create a positive subset by itself.

## What changed versus the single-day slice

| sample | requests | fills | resolved / filled conditions | copy net | unit |
|---|---:|---:|---:|---:|---:|
| 2026-11-04 frozen slice | 244 | 82 | 13 / 39 | -$39.433827 | -3.78c |
| pooled extension | 280 | 92 | 13 / 41 | -$45.130167 | -3.91c |

The extension added 36 requests and 10 fills but no new resolved condition;
copy net worsened by about **$5.70**. It does not rescue the forward branch.

## Branch controls

All controls remain negative:

| scenario | requests | fills | net | unit | verdict |
|---|---:|---:|---:|---:|---|
| all taker | 1,025 | 379 | -$1,417.97 | -42.63c | DATA_BLOCKED |
| fresh any | 629 | 244 | -$861.97 | -38.66c | DATA_BLOCKED |
| prior same maker | 354 | 128 | -$531.58 | -51.73c | DATA_BLOCKED |
| prior opposite maker | 99 | 27 | -$133.48 | -56.35c | DATA_BLOCKED |

No broad taker or inventory-context subset is a demonstrated replacement.

## Threshold sensitivity

| target VWAP max | requests | fills | net | unit | verdict |
|---:|---:|---:|---:|---:|---|
| 0.10 | 211 | 76 | -$40.47 | -3.88c | DATA_BLOCKED |
| 0.20 | 261 | 87 | -$35.05 | -3.14c | DATA_BLOCKED |
| 0.30 | 280 | 92 | -$45.13 | -3.91c | DATA_BLOCKED |
| 0.40 | 306 | 97 | -$51.82 | -4.36c | DATA_BLOCKED |
| 0.50 | 315 | 98 | -$55.18 | -4.61c | DATA_BLOCKED |

The 0.20 cell is less negative but still negative and below the fill gate.
It is a descriptive sensitivity cell, not a new gate or promotion candidate.

## Data-accuracy checks

- lifecycle per-fill price integrity: **6,806 / 6,806 matched**;
- lifecycle tx/side VWAP integrity: **6,080 / 6,080 matched**;
- one earlier group mismatch was a floating-point `1e-17` edge above the 1c
  tolerance and was fixed with an epsilon in
  `target_order_lifecycle_audit.py`; orders/fills hashes were unchanged;
- effective-outcome provenance: `sample.effective_outcomes_sha256` is
  persisted in `result.json`; `FORWARD_STATUS.json` now fails closed if it is
  missing or differs from the verified-only recomputation; current hash is
  `4cbedee7300511cf8c0b72f9160e3b6ddb0b40e98cb6b024aa36cbf33738b7d9`;
- independent Stage-T audit: `ok=true`, all copy and target reconciliation
  checks pass;
- no MERGE/CONVERSION, no outcome-based signal filtering, and no new
  price/concentration gate;
- 30s delay, first causal book, 300s max wait, ask + 1 tick, 1c cap, shared
  displayed depth, select-only inventory.

## Decision

Do not promote or tune this sample. It remains **DATA_BLOCKED** because
coverage is **13/41** and fills are **92 < 100**. Continue extending the
forward window with new target activity until the existing gates can be
evaluated on a sufficiently large sample; do not lower the gates or add a
new filter to make this sample look viable.

## 2026-11-06 settlement refresh

The pooled frozen sample is now refreshed to **33 / 41 = 80.49%** settlement
coverage. The 280 requests / 92 fills / 1,155.374208 shares are unchanged.
Net worst/best is **-$30.1302 / +$428.6132**.

Resolved-only attribution covers **68 fills / 696.630874 shares / $33.109913
cost**, with **-$2.109913 PnL = -0.303c/share**. There are **3 winning fills /
65 losing fills** and **2 winning conditions / 31 losing conditions**; the top
five positive events account for 100% of event PnL and leave-top5 is
**-$30.20**. The pooled extension therefore confirms rather than rescues the
single-day negative result. See
`STAGE_T_FORWARD_POOLED_SETTLEMENT_REFRESH_2026-11-06_RESULT.md`.

Production remains **NO-GO / no real money / no leverage**.
