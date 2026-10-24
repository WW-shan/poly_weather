# h12 forward checkpoints

## 2026-10-24 10:4x CST environment prune (NOT a verdict)

- Stopped 76 historical shadow arms. Before: 90 shadow processes, 76 old ones
  using ~41.9% CPU and ~34.8% memory while repeatedly scanning multi-GB tape.
  After: exactly 14 official arms, load fell from 5.0/9.6/9.7 to 2.2/4.8/7.3.
- The prune exposed a ~135s quote stall at 10:28:07-10:30:33 CST. Official
  PIDs and `start.json` did not change; this gap is recorded, not backfilled.
  The cause is **not established** (local load and upstream CLOB/proxy latency
  are both candidates).
- `watchdog.py` now supervises `ACTIVE_DAEMONS` only (7 data services + 14
  forward arms); `--all-arms` restores the historical sweep. `sweeper.py` now
  sleeps at least 5s per cycle and waits out `pmlib` breaker cooldowns instead
  of spinning on immediate `None` fetches. Restarted at 10:38 CST; 10,533
  prints re-seeded.
- All 14 ledger audits after the prune: 0 real mismatches, 0 stale replays,
  0 duplicate fill groups. Evidence:
  `checkpoints/ledger_audit_after_prune_2026-10-24.txt`.
- Quote continuity: 14 official arms had 13-14 gaps >=90s each over their
  pre-prune 10-14h histories; the queue arm has only the 10:28 133s gap.
  No new gaps were observed from 10:35 to 10:55, which is too short to call a
  fix. Recorder books are normally written every 120-160s. See
  `checkpoints/quote_continuity_2026-10-24T1055Z.txt`.
- No gate date changed. q1 remains live authority; 120h is still
  **2026-10-29T02:09:43Z**.

## 2026-10-24 10:12 CST queue-realistic arm (NOT a verdict)

- The historical +$1,791 is **q1**: forced `--fav-size 200` plus
  `--queue --queue-mult 1 --sticky`. The seven original h12 arms have no queue
  model and are an upper bound; on the same two windows the no-queue variant
  nearly doubles fills/volume (10-15: 210→448 fills, 5,787→10,143 shares;
  10-16: 231→420, 7,098→11,050).
- Added one independent arm, `shadow_h12q200m3c500_8095`, with the exact q1
  flags. First nonzero quote **2026-10-24T02:09:43Z** (10:09:43 CST); 120h
  due **2026-10-29T02:09:43Z**, 30d due **2026-11-23T02:09:43Z**.
- The queue arm had 81 active quotes at its first cycle; every interval
  carried a positive `ahead` from the recorded touch depth. Ledger audit:
  0 real mismatches, 0 stale replays, 0 duplicate fill groups.
- First queue-gated fill at 10:14 CST: Istanbul 24-Oct 16C NO @0.81, recorded
  `q_bid_sz=70`. A first 50-share print consumed only queue and did not fill;
  the following 34.9-share print consumed the remaining 20 shares of queue,
  leaving 14.9 shares. The no-queue twin filled 50 and 34.9 on those prints
  respectively. This is a concrete FIFO gating check, not a performance
  verdict.
- At 10:19 CST / 0.2h, the same-since comparison is queue **2 fills / $30**
  vs no-queue **5 fills / $109**. This is only an early rate check, but the
  ~0.4 fill ratio is consistent with the historical q1/no-queue gap; do not
  infer edge from two fills.
- `start.json` now has 8 arms: `common_start_utc` remains
  **2026-10-24T00:00:34Z** (earliest), `all_arms_live_utc` is
  **2026-10-24T02:09:43Z**, and `pending` is empty.
- The original seven remain useful as a no-queue upper-bound/pace control.
  Live authority belongs to the queue arm; a no-queue PASS alone is not enough.

## 2026-10-24 09:55 CST data-integrity checkpoint (NOT a verdict)

- Found and fixed a self-consistent duplicate fill: old/new quote intervals
  shared the same boundary second, so one print filled both 25-share NO bids
  on `h8l3f50_8095` (Hong Kong 33C, print `BUY YES 100 @0.071`). The arm had
  25 extra shares / $23.225; event and state were repaired together and the
  backup is `events.jsonl.bak_boundary_20261024T0145Z`.
- Root cause: `shadow.process_prints()` used inclusive `[t0,t1]`. It now uses
  half-open `[t0,t1)`; regression `test_shadow_boundary.py` covers both the
  boundary second and one second before it. Full suite: **176 passed**.
- All seven h12 arms were restarted on the fixed code at about 09:49 CST.
  `start.json` still says **2026-10-24T00:00:34Z**; the restart caused less
  than one minute without quotes and did not reset age/state. Every arm has
  one process and a fresh heartbeat.
- Ledger audit all seven: 0 real mismatches, 0 stale replays, 0 duplicate
  fill groups.

| arm | fills | buy$ | realized$ | c/sh | eq_mkt | maxinv | maxDD | open$ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `h12j100_8095` | 29 | 540 | +1.50 | 0.21 | +3.29 | 581 | 14.41 | 424 |
| `h12j20_8095` | 31 | 189 | +0.71 | 0.27 | +1.60 | 189 | 4.33 | 126 |
| `h12s4j300_8095` | 36 | 1,075 | +4.04 | 0.30 | -7.71 | 1,106 | 16.39 | 917 |
| `h12s4j300c500_8095` | 42 | 1,275 | +4.04 | 0.26 | -7.41 | 1,325 | 16.39 | 1,118 |
| `h12s4j300m3c500_8095` | 42 | 1,275 | +4.04 | 0.26 | -7.41 | 1,325 | 16.39 | 1,118 |
| `h12s4j200m3c500_8095` | 46 | 1,177 | +3.41 | 0.24 | -8.46 | 1,217 | 11.71 | 1,050 |
| `h12s4j200m3c500_8090` | 11 | 218 | +0.60 | 0.22 | -3.12 | 246 | 5.04 | 204 |

- This is only the 1.8h checkpoint with the full pre-registered thresholds
  applied (`3.83c / 200 fills / $2K`); every row is `FAIL:fillsbuyequnit` or
  `FAIL:fillsbuyunit` because the sample is far below 120h. The labels do not
  mean the arms failed. No early gate is run; 120h is due
  **2026-10-29T00:00:34Z**.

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

## 2026-10-24 11:4x CST — depth-filter A/B pre-registered

- New arm: `shadow_h12q200m3c500d100_8095`. It is the q1 queue arm plus
  `--max-touch-depth 100`; all other parameters are unchanged.
- First nonzero quote: **2026-10-24T03:37:32Z** (11:37:32 CST), 81 quotes.
  120h gate due **2026-10-29T03:37:32Z**; 30-day gate due
  **2026-11-23T03:37:32Z**.
- Historical seven-window replay: **+$1,837 / 29,089 shares / 6.32c /
  7-of-7**, max inventory **$4,892**, top event **5.8%**, top-5 **23.2%**.
- Independent 10-13 pre-window: unchanged from baseline at **+$40 / 456
  shares**. 2x FIFO: **+$1,430 / 6.49c / 6-of-7**; 5x: **+$827 / 6.70c /
  5-of-7**.
- The filter only affects quotes that join the recorded touch. An improve
  quote above the touch has an empty queue and is not filtered.
- The 120h/30-day gates are unchanged. The arm's clock starts at its own first
  nonzero quote, not at process start and not at the common h12 start.
- This is a selected seven-window result. It is **not** a historical PASS and
  does not replace `shadow_h12q200m3c500_8095` as live authority. Both arms
  are judged independently.

## 2026-10-24 11:15 CST — research-load quote gap

All existing h12 arms recorded a **~2 minute gap** at 11:15:14–11:17:49
(example: queue arm 121s, 11:15:40→11:17:41). The gap overlaps the local
seven-window replay sweep; the depth-cap arm (started 11:37:32) has none.
Treat local replay load as a candidate, not a proven cause. Heavy replay runs
must not share the forward host during the 120h sample; gaps are recorded and
never backfilled or converted into a new start time.

## 2026-10-24 11:48 CST — d100 first fill and live coverage sanity

- `d100` first nonzero quote 11:37:32 CST; first fill 11:44:03 CST,
  NO@0.904, 8.94 shares (`q_bid_sz=5`), so the new arm is live and not stuck.
- Target's recent 30m activity had 21 highest-temperature NO buys in the
  0.80–0.95 band (127.3 shares / 5 conditions). Both q200 and d100 were
  quoting 4 of those 5; the missing one was Karachi 10-25, about 32h to
  expiry and outside the pre-registered 3–12h window. This is coverage
  sanity only; target BUYs are not seller flow and do not imply our fills.

## 2026-10-24 12:00 CST — four-hour snapshot

- q200: age 1.84h, 22 fills, realized +$1.05, eq_mkt +$1.89, open $266.
- d100: age 0.38h, 4 fills, realized $0, eq_mkt +$0.19, open $41.
- Both ledgers OK; no new quote gap after 11:17. These are early reads, far
  below the 120h gate.
- Settlement: active-arm cohort 10-22 20%, 10-23 79%; but the full highest
  universe is only 10-22 138/519=26.6%, 10-23 355/510=69.6%. Both are far
  from 95%, so the eighth historical window is not yet admissible.

## 2026-10-24 12:35 CST — weather-refresh quote stall fixed

- **12:02:22–12:05:46 CST:** all official arms stopped updating quotes for
  **181s**. Cycle 224 took 105.7–124.7s per arm; recorder stayed healthy.
- Root cause: `shadow.load_pyes()` synchronously called `weather.annotate()`
  when the probs snapshot was older than 45 minutes. Probs files written at
  12:04:54–12:05:04 match the recovery time.
- **Not a one-off:** official-start continuity audit found 3.4–4.5% of elapsed
  time in >=90s gaps before the fix: original h12 4.06–4.46%, q200 4.44%,
  d100 3.42%, forward3 3.71–3.90%. The cadence matches the 45-minute probs
  expiry. Official clocks stay unchanged and gaps are not backfilled.
- Fix: new supervised `scripts/weather_daemon.py` refreshes every 20 minutes;
  `shadow.load_pyes()` now reads the last complete snapshot and never fetches
  inline. Full suite: **212 passed**.
- Watchdog restarted 12:27:45 CST; all 15 official arms restarted 12:30:47 CST.
  q200's own restart gap was ~59s (12:29:54→12:30:53). Official first-quote
  clocks were not changed; gaps are recorded, never backfilled.
- Ledger audit after restart: 9 h12 + 6 forward3 arms all have 0 real
  mismatches and 0 stale replays. h8l3j20 has one historical duplicate event
  group but no real mismatch.
- Controlled evidence: weather refresh at 12:32:54 took **59.6s** while q200
  cycles 279–282 continued at the normal 30s cadence. No quote gap.
- Second, scheduled validation: the 12:52:54 refresh took **103.2s**; q200
  cycles 315–324 continued at 30s cadence, max step 31s, no >=90s gap.
  Evidence: `post_fix_weather_refresh_2026-10-24T1255Z.json`.
- Post-fix segment from 12:30: all 15 official arms have **0 gaps >=90s**;
  maximum step 53s at the restart boundary, q200/d100 max 31s.
  Evidence: `post_fix_continuity_2026-10-24T1255Z.json`.
- Heartbeat-based report (`forward_gap_report.py --since 2026-10-24T04:30:47Z`)
  also shows **0 gaps / 0s** for 9 h12 and 6 forward3 arms. The full heartbeat
  window (10:57–13:00) still shows 3.32–4.15% h12 gaps, all before the fix.
  Evidence: `gap_report_*_2026-10-24T1300Z.json`.
- Continuity evidence: `quote_continuity_2026-10-24T1237Z.json` and
  `quote_continuity_forward3_2026-10-24T1237Z.json` (pre-fix logs).
- 12:35 read: q200 age 2.42h, 43 fills, realized +$4.54, eq_mkt −$29.65,
  open $674; d100 age 0.96h, 24 fills, realized $0, eq_mkt −$27.79, open $513.
  Both remain far below the 120h gate.

## 2026-10-24 13:18 CST — slowest scheduled weather refresh, still no quote gap

- Weather daemon refresh started 13:14:38 and completed 13:18:27: **229.4s**
  (previous observed: 59.6s and 103.2s). The interval is measured after a
  successful refresh completes, not from its start.
- q200 and d100 each kept **60 distinct quote cycles** over 30 minutes,
  max step **31s**, no >=90s gap. All 15 official arms have 0 heartbeat gaps
  since 04:30:47Z.
- Latest complete snapshot `data/weather/probs_1792819107.json`; quote desks
  continued on the prior snapshot during the upstream fetch.
- 13:22 status: q200 3.21h / 54 fills / +$4.54 / eq_mkt −$56.01 / open $883;
  d100 1.75h / 35 fills / $0 / eq_mkt −$59.57 / open $722. Early marks only.

## 2026-10-24 13:25 CST — fill mix and ledger audit after the slow refresh

- q200 and d100 ledger audits are both **OK** after the 229.4s weather
  refresh: 0 real mismatches, 0 stale replay conditions, 0 duplicate fill
  groups; 6/5 rounding-only conditions respectively.
- q200: 54 fills = 49 NO initiation + 5 YES pair completion at 0.04–0.06;
  median size 15. NO entry bands: **6 / 5 / 38** at 0.80–0.85 / 0.85–0.90 /
  0.90–0.95. The five YES completions are consistent with strict pair
  completion, not a separate directional YES arm.
- d100: 35 NO fills, median 15; every recorded touch depth at fill was
  **<=60 shares**, so the 100-share cap is not being bypassed.
- `reward_watch.py` ceiling is **$36.61/day per arm** over four visible
  markets; it is not in shadow P&L, the 120h gate, or the 30-day gate.

## 2026-10-24 14:20 CST — eighth-window out-of-sample replay

- Calibrated exact q200 parameters (including min-leg 0.80, max-leg 0.95,
  max-yes-mid 0.7) and the 5,954-condition allow-list reproduced the
  10-14 control: **101 fills / 2,441 shares / +$18**.
- Eighth window 10-21→22 baseline: **196 fills / 3,962 shares / −$274 /
  −6.92c**, coverage 98.6%, unresolved $41. No-cap baseline was −$263.
  The two largest losses were 200-share NO fills at SF 0.83 (−$166) and
  Miami 0.80 (−$160); six of 40 events were negative.
- 0.85–0.95: **+$80** on the eighth window, but seven-window edge fell from
  6.32c to 5.01c and eight-window edge was 4.68c. Low-band size 67:
  eight-window +$1,339 / 4.40c / 6-of-8. Neither variant is adopted.
- Eight-window base total: **+$1,563 / 33,051 shares / 4.73c / 7-of-8**.
  The target's provisional same-window result was +$232; the target beat us
  on this one day. Official forward arms and gates are unchanged.

## 2026-10-24 13:27 CST — all 15 forward ledgers OK

- Re-audited 9 h12 arms and 6 forward3 arms after the 229.4s weather refresh.
  Every arm returned `ledger audit: OK` with 0 real mismatches, 0 stale
  replay conditions and 0 duplicate fill groups.
- `h8l3j20` shows the previously documented historical duplicate event group
  (`print_ts=1792810641`, NO 0.934, 1.04 shares); state/replay reconciliation
  is clean, so it is not a new incident.
- Rounding-only condition counts are 4–36; no gate or state was changed.
