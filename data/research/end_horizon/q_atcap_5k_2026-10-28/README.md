# $5K q-at-cap clean-six/OOS replay (2026-10-28)

## Question

The target address completes many more held-NO positions than the current
candidate.  This run tests one narrow version of that behavior: keep every
initiation band and the low-sleeve at-cap rule unchanged, but move a held-NO
**q-sleeve** completion bid to the highest post-only maker price that still
locks at least 3c.  The question is whether this improves the `$5K` at-cap
candidate without weakening unit edge or out-of-sample stability.

This is a strategy diagnostic, not a live-money authorization.

## Inputs and invariant configuration

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Supplemental settlement cache:
  `data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- Clean-six: `b15,b16,b18,b19,b20,b21`; OOS: `b22,b23`
- Half-open windows `[12:00Z, next 12:00Z)`
- `--exposure 5000 --max-event 500 --max-quotes 300`
- q sleeve: NO 0.80–0.95, 3–12h, sizes 200/67/5; **q completion at cap,
  minimum locked edge 3c**
- low sleeve: NO 0.80–0.85, 24–48h, size 250, initiation edge 3c; low
  completion at cap 3c
- `--gate --settle-during --paper-arrival-filter --sweep-dedup`,
  `--mid-hist-mode cycle`, 30-second cycles, 2x/4x FIFO

The only strategy delta versus the `$5K` at-cap baseline is the q-sleeve
completion rule.  The low sleeve, bands, sizes, event cap and all frozen-data
flags are identical.

## Results

All values are USD except edge (cents per bought share), merge/buy (share
percentage) and maxDD (worst last-mid window drawdown).

| scope | variant | total | edge | fills | merge P&L | merge/buy | worst maxDD |
|---|---|---:|---:|---:|---:|---:|---:|
| clean-six 2x | baseline | +$1,324.15 | 6.954c | 638 | +$36.16 | 4.61% | $427.42 |
| clean-six 2x | q-at-cap 3c | **+$1,408.73** | **7.126c** | 693 | **+$44.65** | 4.69% | $440.19 |
| clean-six 4x | baseline | +$1,021.47 | 7.745c | 367 | +$23.34 | 4.22% | $386.85 |
| clean-six 4x | q-at-cap 3c | **+$1,082.41** | **7.910c** | 406 | **+$32.55** | 4.62% | $385.99 |
| OOS 2x | baseline | +$380.50 | **8.692c** | 169 | +$6.56 | 3.47% | $130.49 |
| OOS 2x | q-at-cap 3c | +$394.04 | 8.376c | 195 | +$11.52 | 4.61% | $129.47 |
| OOS 4x | baseline | **+$300.83** | **10.574c** | 97 | +$3.55 | 2.43% | $117.87 |
| OOS 4x | q-at-cap 3c | +$293.74 | 10.005c | 109 | +$5.14 | 3.29% | $117.27 |

Per-window total deltas (q-at-cap minus baseline):

| window | clean 2x | clean 4x | OOS 2x | OOS 4x |
|---|---:|---:|---:|---:|
| b15 | +$2.01 | +$0.84 | — | — |
| b16 | +$50.84 | +$46.23 | — | — |
| b18 | −$6.67 | +$1.30 | — | — |
| b19 | +$38.00 | +$16.13 | — | — |
| b20 | +$3.59 | −$3.12 | — | — |
| b21 | −$3.18 | −$0.44 | — | — |
| b22 | — | — | −$0.40 | +$0.64 |
| b23 | — | — | +$13.94 | −$7.73 |

## Interpretation

The q-at-cap rule does what it was designed to do: it increases merge P&L in
all four scopes (+$8.50/+$9.22 clean-six, +$4.97/+$1.59 OOS) and raises
merge/buy, especially in OOS where the baseline has fewer completed q pairs.
It does **not** turn the strategy into the target's merge-heavy profile:
merge is still only about 3% of clean-six P&L and 2–3% of OOS P&L.

The total improvement is not statistically stable.  The paired clean-six
deltas are `[+2.01, +50.84, -6.67, +38.00, +3.59, -3.18]` at 2x, mean
**+$14.10**, t **1.43**, 95% CI **[-$5.20, +$33.40]**, crossing zero.  At 4x
they are `[+0.84, +46.23, +1.30, +16.13, -3.12, -0.44]`, mean **+$10.16**,
t **1.31**, 95% CI **[-$4.99, +$25.30]**.  The OOS 2x total gain is
**+$13.54** but unit edge falls **0.316c**; OOS 4x is **-$7.09** and unit edge
falls **0.569c**.

The risk picture is also not an improvement everywhere: clean-six 2x worst
last-mid maxDD rises by **$12.76**, while clean-six 4x and OOS fall by less
than a dollar.  A higher merge count therefore did not reduce the worst
inventory path in the main stress case.

## Audit

`scripts/audit_replay.py` rebuilt fills, buys, merges, settlement, marks,
quote/tick causality and event caps from the frozen tape and supplemental
settlement cache:

**16/16 payloads OK, 0 errors** (`audit.json`, `audit.log`).  All payloads
report settlement coverage **1.0**, zero unresolved cost and zero unknown
settlement cost.

## Decision

**Watchlist only; not promoted.**  q-at-cap is a plausible way to recover a
little more merge cash, but the incremental total and edge are neither
statistically convincing nor stable across 4x and OOS.  The main candidate
remains **low85 at-cap 3c (`b250_atcap3c`)**.  No paper/live profile or
parameter was changed, and the current status remains **NO-GO: no real money,
no leverage**.

The next research priority is first-leg/residual selection and actual
completion quality, not forcing a higher merge/buy ratio.

## Reproduction

The exact flags are recorded in every payload's `config` field.  The
independent audit can be rerun with:

```bash
OUT=data/research/end_horizon/q_atcap_5k_2026-10-28
TAPE=data/research/_frozen/tape_20261025T1850Z
SETTLE=data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028
python3 scripts/audit_replay.py \
  --glob "$OUT/[b]*.json" \
  --json-out "$OUT/audit.json" \
  --prints "$TAPE/gt.jsonl" --prints "$TAPE/trades.jsonl" \
  --universe-file "$TAPE/universe.json" \
  --universe-hist-file "$TAPE/universe_hist.jsonl" \
  --universe-old-file "$TAPE/universe_old.json" \
  --books-file "$TAPE/books.jsonl" \
  --resolution-times "$SETTLE/resolution_times.json" \
  --settled-file "$SETTLE/settled_cache.json"
```
