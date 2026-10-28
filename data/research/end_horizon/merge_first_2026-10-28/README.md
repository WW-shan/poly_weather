# Merge-first versus edge-heavy (2026-10-28)

## Question

之前的 merge 增强仍然带着 2c/3c 的 quote edge 和 0.98 pair cap，所以严格说
不是“先做 merge，再优化 edge”。本轮先跑真正的 merge-first：quote edge=0、
pair-completion edge=0、fill edge=0、pair cap=1.00，允许单腿，pair-at-cap；
然后再只加 edge，观察残腿成本和总收益。

## Merge-first definition

- 只启用 low sleeve；q sleeve 的 `min_hours/max_hours` 设为 0，不产生报价。
- NO 0.80–0.95，3–48h，size 20，`--low-allow-single-leg`。
- `--pair-cap 1.0 --fill-min-edge 0`；`--low-pair-at-cap --low-pair-min-edge 0`。
- `$5K` exposure、`$500` event cap、300 quotes、30s cycle、300s fresh book。
- `--gate --settle-during --paper-arrival-filter --sweep-dedup`，cycle mid-history。
- 冻结 tape：`data/research/_frozen/tape_20261025T1850Z/`。
- 结算 sidecar：`target_low90_cycle_2026-10-28/supplement_resolution_20261028/`。
- clean-six：b15,b16,b18,b19,b20,b21；OOS：b22,b23；2x/4x FIFO。

## Tick bug caught by the independent audit

第一次 b21 回放被 `audit_replay.py` 拦下：两笔 maker fill 的价格是 `0.036`，
但该市场 tick 是 `0.01`。根因是 `shadow.make_quotes` 在构造 quote row 时优先
使用 book tick；tick migration 期间 book tick 可能是旧的 `0.001`，而
`ladder_order_rows` 又用 universe tick `0.01` 标记订单，于是产生 off-grid 价格。

修复：`shadow.make_quotes` 现在优先使用当轮 universe tick，book tick 只作
fallback。回归测试：
`scripts/test_pair_replay_queue.py::test_make_quotes_prefers_universe_tick_over_stale_book_tick`。

修复对当前主候选的影响很小但真实存在：

| scope | pre-tickfix | post-tickfix |
|---|---:|---:|
| clean-six 2x | +$1,324.15 | **+$1,322.50** |
| clean-six 4x | +$1,021.47 | **+$1,021.12** |
| OOS 2x | +$380.50 | +$380.50 |
| OOS 4x | +$300.83 | +$300.83 |

所有下面使用的 payload 都是 post-fix；`diag/`、`clean6/`、`oos/`、`bands/`、
`mid/`、`mid_clean6/` 是 pre-fix 诊断，只作历史记录，不能作为最终证据。

## Results

### b15 edge ladder (2x, post-fix)

| edge | fills | buy$ | merge$ | settle$ | total$ | edge | maxDD$ |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0c | 1,340 | $8,325.68 | +$126.64 | -$164.21 | **-$37.57** | -0.254c | $286.06 |
| 1c | 1,251 | $8,149.87 | +$161.78 | -$140.70 | +$21.07 | 0.150c | $271.65 |
| 2c | 1,061 | $7,365.37 | +$173.88 | -$103.70 | +$70.18 | 0.568c | $240.38 |
| 3c | 726 | $5,843.22 | +$125.66 | +$42.12 | **+$167.78** | 1.880c | $393.09 |

### clean-six, 2x, edge ladder (post-fix)

| edge | fills | total$ | edge | merge$ | settle$ | positive | worst maxDD$ |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0c | 6,679 | **-$580.85** | -0.798c | +$432.37 | -$1,013.22 | 1/6 | $338.67 |
| 1c | 6,103 | **-$336.51** | -0.491c | +$585.77 | -$922.28 | 3/6 | $370.65 |
| 2c | 4,936 | **+$226.50** | 0.394c | +$638.92 | -$412.42 | 5/6 | $378.06 |
| 3c | 2,915 | **+$564.30** | 1.546c | +$404.44 | +$159.86 | 5/6 | $393.09 |

The 1c row was added after the first merge-first run to close the edge ladder
between 0c and 2c.  It increases merge P&L versus 0c (+$586 vs +$432) but
still has a negative residual (-$922), so the extra pair lock does not make
the book safer.  All six new payloads pass `audit_replay.py` (6/6, 0 errors).

### 3c clean-six, 2x/4x, versus current candidate

| strategy | queue | total$ | edge | fills | merge$ | settle$ | positive | worst maxDD$ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| current `b250_atcap3c` | 2x | **+$1,322.50** | **6.939c** | 640 | +$37.04 | +$1,285.47 | 5/6 | $427.42 |
| merge-first 3c | 2x | +$564.30 | 1.546c | 2,915 | +$404.44 | +$159.86 | 5/6 | $393.09 |
| current `b250_atcap3c` | 4x | **+$1,021.12** | **7.742c** | 365 | +$23.60 | +$997.51 | 6/6 | $386.85 |
| merge-first 3c | 4x | +$552.62 | 2.578c | 1,684 | +$244.93 | +$307.69 | 6/6 | $239.68 |

### OOS b22+b23, 2x/4x

| strategy | queue | total$ | edge | fills | merge$ | settle$ | worst maxDD$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| current | 2x | +$380.50 | **8.692c** | 169 | +$6.56 | +$373.95 | $130.49 |
| merge-first 3c | 2x | +$387.14 | 4.733c | 690 | +$97.67 | +$289.47 | **$38.87** |
| current | 4x | **+$300.83** | **10.574c** | 97 | +$3.55 | +$297.28 | $117.87 |
| merge-first 3c | 4x | +$248.06 | 5.273c | 380 | +$58.49 | +$189.57 | **$26.04** |

### Target-like mid-band 0.50–0.70 (3c, clean-six, 2x)

This is the band where the target's own activity sample is most pair-lock
dominated.  It does **not** transfer to our fill model:

| fills | total$ | edge | merge$ | settle$ | positive | worst maxDD$ |
|---:|---:|---:|---:|---:|---:|---:|
| 1,539 | **-$126.08** | -1.111c | +$258.77 | -$384.85 | 3/6 | $137.44 |

## Read

1. **Pure merge-first loses.** At 0c, clean-six is -$580.85. Merge P&L is
   positive (+$432), but the residual settlement loss (-$1,013) is larger.
   “Ignore edge” is not viable on this tape.
2. **Edge still matters, but not monotonically in merge volume.** 1c already
   increases merge P&L versus 0c (+$586 vs +$432), yet its residual remains
   -$922 and total is -$336.51.  2c has more merge P&L than 3c (+$639 vs
   +$404), but 3c has the best total because its residual turns positive
   (+$160 vs -$412).  The target's high merge share cannot be copied by
   simply lowering the edge gate.
3. **3c is the best merge-first point.** It reaches 71.7% merge share of P&L at
   2x (44.3% at 4x) and 5/6 positive windows, but its clean-six total is only
   42.7% of the current candidate at 2x and 54.1% at 4x; unit edge is 22%/33%
   of the current candidate.
4. **OOS is the one place merge-first looks competitive on total.** At 2x it
   is +$387.14 vs +$380.50, with much lower maxDD ($38.87 vs $130.49), but the
   unit edge is only 4.733c vs 8.692c and 4x total is lower.  This is a real
   risk/drawdown observation, not a promotion: the clean-six evidence is much
   weaker and the OOS sample is only two windows.
5. **The target mid-band pair lock does not transfer.** 0.50–0.70 is negative
   in clean-six despite positive merge P&L; residual settlement overwhelms the
   lock.  This closes the “target-style mid-price merge engine” branch.

## Decision

- Do **not** promote merge-first to paper/live.
- Do **not** change `b250_atcap3c` parameters; do not restart PID 73832.
- Keep merge-first 3c as a **risk/drawdown watchlist**, not a main candidate.
- Current main candidate remains `b250_atcap3c`; the 72h/120h paper gates still
  control any real-money decision.

## Audit and reproduction

- `audit_replay.py`: current **16/16**, merge **19/19**, edge ladder
  **18/18** (0c/1c/2c), mid-band **6/6**, all **0 errors**.
- All scopes have settlement coverage 1.0 except b23 merge 2x **0.999443**.
- Reproduce with `replay_postfix.sh`, `replay_postfix_edge_clean6.sh`, and
  `replay_postfix_mid.sh` in this directory; current candidate with
  `data/research/end_horizon/tickfix_2026-10-28/replay_current.sh`.
- Aggregate: `summary.json`; audits: `postfix_audit.json`,
  `postfix_ladder_audit.json`, `postfix_ladder_audit_1c.json`,
  `postfix_mid_audit.json`,
  `data/research/end_horizon/tickfix_2026-10-28/current_audit.json`.

Status: **historical replay evidence only; NO-GO for real money.**
