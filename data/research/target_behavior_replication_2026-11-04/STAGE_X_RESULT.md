# Stage X — Live-Observable Cheap-YES Target-Buy Copy

- **Date:** 2026-11-05
- **Status:** exploratory, post-hoc; not promotable.
- **Production:** **NO-GO**.
- **Reproducer:** `scripts/target_live_cheap_yes_copy.py`
- **Independent audit:** `scripts/audit_target_live_cheap_yes_copy.py`
- **Tests:** `scripts/test_target_live_cheap_yes_copy.py`,
  `scripts/test_audit_target_live_cheap_yes_copy.py`

## Question

Can the positive cheap-YES target branch be copied using only fields available
from the public activity feed, without waiting for on-chain maker/taker labels
or prior-maker history?

The live-observable signal is exactly:

```text
target wallet + BUY + YES + price < 0.30 + size > 5 shares
```

The size floor is not an optimized price gate. Stage R shows the target's
normal maker branch is fixed at 5 shares; the variable-size branch is the taker
/ larger add-on branch. The test copies the target's observed size, waits 30s,
uses the first causal book, pays ask + 1 tick, caps at 1c adverse slippage and
displayed depth, and holds select-only with no MERGE or CONVERSION.

## Corrected split

The first version accidentally overlapped the early window with the late
window by 2h40m. Those two original early outputs are marked `SUPERSEDED.md`
and are not used below. The canonical split is:

| segment | start inclusive | end inclusive |
|---|---|---|
| early | `2026-10-14T00:00:00Z` | `2026-10-26T23:59:59Z` |
| late | `2026-10-27T00:00:00Z` | `2026-11-03T23:59:59Z` |

## Primary results

Both windows use the full local `universe_hist` ladder map and the strict
exact-outcome union.

| signal window | signals | fills | shares | net worst | unit | coverage | request coverage | CI95 event-mean net | verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10/14–10/26 strict | 3,945 | 658 | 8,976.47 | **-$278.15** | **-3.10c** | 100.00% | 77.36% | [-0.668, -0.204] | **REJECTED** |
| 10/27–11/03 | 2,982 | 592 | 8,657.89 | **+$209.69** | **+2.42c** | 95.89% | 65.79% | [-0.207, +1.345] | **EXPLORATORY_POSITIVE_NOT_PROMOTABLE** |

The sign reverses across the two windows. The late positive result is also
tail-concentrated: top-5 event share is 59.8%, and the event CI crosses zero.
Canonical outputs:

- `stage_x_live_cheap_yes_size_gt5_2026-10-14_10-26_strict/`
- `stage_x_live_cheap_yes_size_gt5_2026-10-27_11-03/`

### Size-bin stability

The size floor does not rescue the branch. These are fill-level economics:
each copied fill is assigned to the bin of the target signal size, and the
per-fill net uses its exact settlement outcome. Unresolved fills pay zero.
Every row below reconciles to the event-level total.

| target size | early net | late net | early unit | late unit |
|---|---:|---:|---:|---:|
| 5–8 | -$19.01 | +$8.52 | -4.29c | +2.91c |
| 8–10 | -$129.47 | -$2.93 | -11.79c | -0.44c |
| 10–20 | -$32.03 | +$19.60 | -1.56c | +1.10c |
| 20–50 | -$84.00 | +$198.42 | -1.75c | +3.77c |
| >50 | -$13.64 | -$13.93 | -2.35c | -2.14c |

The large-size bins flip sign; the 8–10 and >50 bins are negative in both
windows. This is regime dependence, not a stable target edge.

## Broad live branch

Removing the `size > 5` floor and copying all cheap YES target BUYs in the
target's observed size also fails:

| signal window | signals | fills | shares | net worst | unit | coverage | request coverage | CI95 event-mean net | verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10/14–10/26 strict | 23,591 | 3,426 | 20,848.14 | **-$504.84** | -2.42c | 100.00% | 76.58% | [-0.967, -0.293] | **REJECTED** |
| 10/27–11/03 | 14,789 | 1,929 | 14,538.46 | **-$11.24** | -0.08c | 95.51% | 66.64% | [-0.663, +0.767] | **REJECTED** |

Canonical outputs:

- `stage_x_live_cheap_yes_all_sizes_2026-10-14_10-26_strict/`
- `stage_x_live_cheap_yes_all_sizes_2026-10-27_11-03/`

## Data-accuracy review

- Signals are independently re-selected from raw activity by
  `audit_target_live_cheap_yes_copy.py`; every stored signal identity matches.
- Deduplication key is `(tx, condition, timestamp, side, price, size)`.
- Selection is by exact signal timestamp, not event date.
- No settlement outcome is used for entry selection.
- The ladder metadata comes from the full local universe, not only events
  already represented in a prior selected-signal file.
- Books are strictly the first snapshot at or after the 30-second execution
  timestamp; no pre-signal or future book is reused.
- Displayed ask depth is shared per stable book snapshot, not per request.
- Execution pays ask + one tick and rejects fills beyond 1 cent of adverse
  slippage.
- MERGE and CONVERSION are disabled in both the primary and controls.
- Unresolved positions are zero in net-worst; settlement coverage remains in
  the denominator and is not filtered away.
- The independent audit reconstructs all four canonical result summaries,
  every fill price/time/size, depth consumption, settlement economics, and
  effective-outcome hash. All checks pass.
- Each window has exactly one selected condition absent from the local ladder
  map; none of those conditions filled, so no PnL or book was inferred for
  them.

## Decision

**REJECT the live-observable cheap-YES copy.** The target's size and price
fields are not a stable standalone edge. Do not tune the size threshold or
price band on these windows. The next valid work is the chain-observable
target-taker branch in Stage AA and its independent forward observation.

Production remains **NO-GO**.
