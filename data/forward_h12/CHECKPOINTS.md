# h12 forward checkpoints

## 2026-10-24 09:30 CST first-quote checkpoint (NOT a verdict)

- All seven arms recorded their first nonzero quote at
  **2026-10-24T00:00:34Z** (08:00:34 CST). `start.json` is complete with
  `pending: []`; every arm is only **1.5h** old at this checkpoint.
- Ledger audit for all seven arms: **OK** -- 0 real mismatches, 0 stale-replay
  conditions, 0 duplicate fill groups. Rounding-only differences remain
  documented as non-blocking.
- `forward_h12_gate.py` dry-run reports age 1.50h and `due=none`; do not run a
  gate early.

| arm | fills | buy$ | realized$ | c/sh | eq_mkt | maxinv | maxDD | open$ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `h12j100_8095` | 17 | 471 | +0.07 | 0.01 | +2.42 | 526 | 14.41 | 480 |
| `h12j20_8095` | 21 | 162 | +0.07 | 0.04 | +1.34 | 174 | 4.33 | 155 |
| `h12s4j300_8095` | 24 | 850 | +1.81 | 0.18 | -1.28 | 890 | 16.39 | 801 |
| `h12s4j300c500_8095` | 28 | 985 | +1.81 | 0.16 | -0.21 | 1,038 | 16.39 | 936 |
| `h12s4j300m3c500_8095` | 28 | 985 | +1.81 | 0.16 | -0.21 | 1,038 | 16.39 | 936 |
| `h12s4j200m3c500_8095` | 31 | 823 | +1.83 | 0.19 | -0.59 | 862 | 11.71 | 771 |
| `h12s4j200m3c500_8090` | 8 | 205 | +0.60 | 0.23 | -4.68 | 246 | 5.04 | 191 |

- `carry_gate --min-age 0` labels these arms `FAIL:fillsbuyunit` only because
  the 120h survival gate requires 200 fills, $2K buys, and 3.83c/unit. The
  early `top_event_profit=55%-100%` readings are likewise small-sample
  artifacts, not concentration verdicts.
- The next real decision is the 120h gate at **2026-10-29T00:00:34Z**; each
  arm is judged independently. No parameter changes and no eighth-window
  backfill without a real settled cohort at >=95% coverage.

## 2026-10-24 01:25 CST pre-window readiness

- Seven arms live; watchdog pid 69999, seven shadow processes present.
- Heartbeats 4–23s old; every `state.json` parses.
- No `Traceback`/`ERROR`/`CRITICAL` in the last 200 log lines of any arm.
- `forward_h12_gate.py` exits cleanly with `no start file yet`.
- Disk free 330 GiB. All arms still `quotes 0`; no start file.
- Nothing to do until the expected 08:00 CST first-quote window.

## 2026-10-24 00:55 CST

- Seven arms live: six original + `shadow_h12s4j200m3c500_8090`.
- All show `quotes 0`; `data/forward_h12/start.json` and `first_quotes.json`
  are absent. This is the expected 12Z→00Z quiet period, not a dead arm.
- First nonzero quotes are expected around **08:00 CST**. The official age of
  each arm starts at its own first nonzero heartbeat, never at process start.
- No gate is due yet; no settlement marks are used.

## Start

- Expected first nonzero quote: **2026-10-24T00:00Z** (08:00 CST).
- `scripts/watchdog.py` polls `first_quotes.json` and writes/updates
  `start.json` as soon as any arm quotes. `pending` lists missing arms and
  `complete` becomes true only when all seven have quoted. The process start
  time is not used.
- Arms: `shadow_h12j100_8095`, `shadow_h12j20_8095`,
  `shadow_h12s4j300_8095`, `shadow_h12s4j300c500_8095`,
  `shadow_h12s4j300m3c500_8095`, `shadow_h12s4j200m3c500_8095`,
  `shadow_h12s4j200m3c500_8090`.

The `m3c500` arm is a new time-to-end A/B: it differs from `c500` only by
`--min-hours-to-end 3`. Seven-window history: **+$1,724 / 33,011 shares /
5.22c / 6-of-7**, maxevent **$500**; 2x FIFO **+$1,306 / 24,353 / 5.36c /
6-of-7**. This is a pre-registered forward test, not a live approval.

The size-200 point earns **+$1,791 / 31,566 shares / 5.67c / 6-of-7**;
2x FIFO **+$1,397 / 23,322 / 5.99c / 6-of-7**. It is the current best
historical size, but remains a forward hypothesis.

The band-only arm `shadow_h12s4j200m3c500_8090` was added before the first
quote window (2026-10-24 00:5x CST). It differs only by `--max-leg-price 0.90`
and dropping the 0.90-0.95 premium. Seven-window history: **+$1,248 / 18,400
shares / 6.78c / 6-of-7**, maxevent **$499**; independent 10-13 pre-window:
**+$48 / 420 / 11.43c**, but **94% of that came from one Seattle event**, so
the independent window is only weak support. On the target's hold-to-settlement
basis, 0.80-0.90 is **+7.63c**, 0.90-0.95 is **+6.16c**, and full 0.80-0.95 is
**+7.05c**, each positive in **6/6 months**; the realized numbers (+3.98c /
+0.92c) include target MERGE/CONVERSION cash. This arm is judged separately;
no gate is lowered and it is not merged with the full-band arm.

Queue stress: 2x FIFO **+$884 / 13,452 / 6.57c / 5-of-7** (356 fills); 5x
**+$542 / 8,114 / 6.68c / 4-of-7** (176 fills, below the 120h pace). The
unit edge survives; the capacity/fill count is the binding constraint.

## 120h survival gate

Run each arm separately, using that arm's `first_nonzero_quotes_utc` from
`start.json` (not the common start). Example shape:

```bash
python3 scripts/carry_gate.py data/shadow_h12s4j300_8095 \
  --since <arm-first-nonzero-utc> \
  --min-age 120 --min-unit-c 3.83 --min-fills 200 --min-buy 2000 \
  --long-term-days 30
```

Required: unit >= 3.83c/share, fills >= 200, buy >= $2K, realized > 0,
eq_mkt > 0, real settlement coverage >= 95%, maxDD < 25% of cap.

## 30-day long-term gate

Same command after 30 days; required: unit >= 4.0c/share, positive cohorts
>= 55%, top-event profit <= 25%, realized/eq_mkt > 0, coverage >= 95%,
maxDD < 25%.

## Rules

- Never substitute a mid mark for an unresolved settlement.
- Do not lower a gate to fit a short sample.
- `h12s4j300` is a capacity A/B, not a replacement for the main forward3
  arms. Its historical 3.97c is below the 4.0c 30-day gate.
- Historical reference: size300/spread4/max12 seven windows **10-14..20**:
  +$1,569 / 39,540 shares / 3.97c / 6-of-7; top event 6.75% of total.
  Target **same seven windows** (files 10-15..21; file date is the window
  END, so they cover starts 10-14..20): +$1,494.73 / 267,354.4 shares /
  0.56c. Our absolute is **105.0%**, a +$74 lead, not a stable exceed.
  The +$1,789 figure is target's earlier 10-13..19 set and is not comparable.
  Six-window sensitivity (ours 10-15..20 / target files 10-16..21):
  +$1,805.97 vs +$1,268.27; this excludes our bad 10-14, so not the headline.
