# h12 forward arms (pre-registered 2026-10-23/24)

Seven original near-expiry arms plus two queue-realistic twins are running in
shadow mode. They are separate from the main forward3 sample
(`2026-10-23T12:30:00Z`) and must be judged separately.

**2026-10-24 10:4x environment note:** the supervisor now runs 15 official
forward arms plus the required data services; 76 historical shadow arms were
stopped after consuming ~42% CPU / ~35% memory. A ~135s market-wide quote stall
occurred at 10:28-10:30 CST; its cause is not established (local load is one
candidate, upstream CLOB/proxy latency another). Official PIDs and start times
did not change. The `sweeper` breaker-spin bug was fixed with a 5s minimum
cycle and a breaker-aware sleep; it was restarted at 10:38 CST and re-seeded
10,533 prints. All 14 ledger audits are OK. The 135s quote gap is recorded, not
backfilled or counted as a strategy outcome. See FINDINGS §340 and
`checkpoints/quote_continuity_2026-10-24T1055Z.txt`.
Since **10:57 CST**, the watchdog archives each official arm's heartbeat
(epoch, mtime, cycle) under `heartbeats/` for minute-resolution gap accounting.
That archive is gitignored runtime data and does not change any gate.

**2026-10-24 11:15 CST research-load gap:** all h12 arms show a ~2 minute
quote gap at 11:15:14–11:17:49, immediately while local seven-window replay
experiments were running. The new depth-cap arm started at 11:37 and has no
gap. This is correlation, not proof, but it is a second local-load candidate
after the 10:28 stall. Do not run heavy replays on the forward host during the
120h sample; use a separate host or accept a recorded gap. A gap is not a
strategy loss or a reason to move the official start.

**2026-10-24 12:02 CST weather-refresh gap (fixed):** all official arms
stalled for **181s** while `shadow.load_pyes()` synchronously refreshed stale
weather probs. The recorder stayed healthy and new probs files appeared at
12:04:54–12:05:04, matching the recovery. A supervised
`scripts/weather_daemon.py` now refreshes every 20 minutes; `shadow.load_pyes()`
only reads the last complete snapshot. Watchdog was restarted at 12:27:45 and
all 15 arms at 12:30:47. q200's own restart gap was ~59s; official first-quote
clocks did not move. A controlled out-of-band refresh at 12:32:54 took 59.6s
while q200 kept its normal 30s cadence. Full suite: 212 passed; all 15 ledgers
have 0 real mismatches and 0 stale replays. See FINDINGS §353.
The first scheduled refresh at 12:52:54 took **103.2s**; q200 cycles 315–324
continued at 30s cadence (max step 31s, no >=90s gap). Post-fix evidence:
`post_fix_weather_refresh_2026-10-24T1255Z.json`.
From 12:30 onward, all 15 official arms have **0 gaps >=90s**; maximum step
53s at the restart boundary. `post_fix_continuity_2026-10-24T1255Z.json`.
The heartbeat-based `forward_gap_report.py` gives the same result: 0 gaps for
all 15 arms after 12:30. Use `python3 scripts/forward_gap_report.py --since
2026-10-24T04:30:47Z` (and `--start-file data/forward3/start.json` for the
six forward3 arms) alongside the gate.

The gap was not isolated: the official-start continuity audit measured
**3.4–4.5%** of elapsed time in >=90s gaps before the fix (original h12
4.06–4.46%, q200 4.44%, d100 3.42%, forward3 3.71–3.90%). This is a
data-quality caveat on the pre-fix portion, not a reason to move the official
start. Gaps are never backfilled and no performance gate is relaxed.
Pre-fix evidence: `quote_continuity_2026-10-24T1237Z.json` and
`quote_continuity_forward3_2026-10-24T1237Z.json`; official-start summary:
`quote_gap_summary_2026-10-24T1237Z.json`.

| arm | size / premium | NO spread | state |
|---|---:|---:|---|
| `shadow_h12j100_8095` | 100 / 50 | < 2c | running, quoted since 00:00:34Z |
| `shadow_h12j20_8095` | 20 / 10 | < 2c | running, quoted since 00:00:34Z |
| `shadow_h12s4j300_8095` | 300 / 100 | < 4c | running, quoted since 00:00:34Z |
| `shadow_h12s4j300c500_8095` | 300 / 100, event cap $500 | < 4c | running, quoted since 00:00:34Z |
| `shadow_h12s4j300m3c500_8095` | 300 / 100, event cap $500, min 3h to end | < 4c | running, quoted since 00:00:34Z |
| `shadow_h12s4j200m3c500_8095` | 200 / 67, event cap $500, min 3h to end | < 4c | running, quoted since 00:00:34Z |
| `shadow_h12s4j200m3c500_8090` | 200 / none, event cap $500, min 3h to end | < 4c | running, quoted since 00:00:34Z |
| `shadow_h12q200m3c500_8095` | 200 / 67, event cap $500, min 3h to end, **queue1+sticky** | < 4c | running, quoted since 02:09:43Z |
| `shadow_h12q200m3c500d100_8095` | 200 / 67, event cap $500, min 3h to end, **queue1+sticky, touch depth <=100** | < 4c | running, quoted since 03:37:32Z |

All use `--max-hours-to-end 12`, stable3h <= 3c, ladder3 + ladder budget,
300s books, 30s cycle, $7.5K exposure, join-touch execution. The seven
original arms have **no queue model** and are an upper bound. The `q200` arm
adds `--queue --queue-mult 1 --sticky`, matching the historical q1 replay.
The `q200d100` arm is identical except for `--max-touch-depth 100`: it skips a
join quote when the recorded touch has more than 100 shares ahead. Seven
windows: **+$1,837 / 29,089 shares / 6.32c / 7-of-7**, top event 5.8%, top-5
events 23.2%; 2x FIFO **+$1,430 / 6.49c / 6-of-7**, 5x **+$827 / 6.70c /
5-of-7**. The independent 10-13 pre-window was unchanged (+$40 / 456 shares),
so this is a separate forward A/B, not a replacement for q200 or a PASS.
The `m3c500` arm additionally skips the last 3 hours before close: seven-window
history is **+$1,724 / 33,011 shares / 5.22c / 6-of-7**, maxevent **$500**;
2x FIFO is **+$1,306 / 24,353 / 5.36c / 6-of-7**. It differs from `c500` only
by `--min-hours-to-end 3`.

The `s200m3c500` arm is the size-200 point of the same rule. Seven windows
(**q1 historical replay**):
**+$1,791 / 31,566 shares / 5.67c / 6-of-7**; 2x FIFO **+$1,397 / 23,322 /
5.99c / 6-of-7**; 5x **+$890 / 12,785 / 6.96c / 5-of-7**. Its 1x A/B halves
are **6.08c / 5.01c**. It is currently the best historical absolute/edge
combination, but was selected on the same seven windows and therefore needs
the independent forward gate. **The +$1,791 is not a no-queue result**; the
seven original arms lack the queue model and overstate fills/absolute P&L.
After the wallet-aware print de-dup, the seven-window q1 re-run is
**1,212 fills / 31,561 shares / +$1,792 / 5.68c**, matching the old headline
within rounding. Queue stress re-runs: q2 **802 / 23,333 / +$1,398 / 5.99c**;
q5 **373 / 12,792 / +$891 / 6.97c**. Unit edge survives 5x queue stress, but
the q5 historical pace is only about 266 fills per 120h, with little margin.

The exact same-window q1 comparison (ours 10-14..20 vs target activity files
10-15..21) is **+$1,791.96 / 31,565.6 shares / 5.68c** versus the target's
whole-book **+$1,494.73 / 267,354.4 shares / 0.56c**, or 119.9% of absolute
profit. That is not a stable win: ours is larger on only **3/7 days**, the
paired daily difference has t=0.44, and its day-bootstrap 95% interval is
**-$773.86 to +$1,298.01**. The target figure is all YES/NO/pair legs while
ours is NO-only, so this is a same-date absolute comparison, not a
risk-adjusted strategy-equivalence proof. See FINDINGS §339.

The `s200m3c500_8090` arm drops the 0.90-0.95 premium tail and quotes only
0.80-0.90. On the target's hold-to-settlement basis, 0.80-0.90 is **+7.63c**
over 66,547 shares, 0.90-0.95 is **+6.16c** over 43,031, and full 0.80-0.95
is **+7.05c**; each band is positive in **6/6 months**. The target's
realized figures (+3.98c / +0.92c) include MERGE/CONVERSION cash and are not
the carry prior. The same local rule on seven windows earned **+$1,248 / 18,400
shares / 6.78c / 6-of-7**, maxevent **$499**; the independent 10-13
pre-window earned **+$48 / 420 / 11.43c**. Absolute profit is lower than the
full-band arm, and 94% of the pre-window profit came from one Seattle event;
this is a long-horizon unit-edge/consistency A/B with weak OOS support, not a
replacement or proven out-of-sample win.

Queue stress: 2x FIFO **+$884 / 13,452 / 6.57c / 5-of-7** (356 fills); 5x
**+$542 / 8,114 / 6.68c / 4-of-7** but only 176 fills, below the 120h
200-fill pace. The edge survives queue stress; capacity does not.

Spread sensitivity at the same size/floor/event cap: 2c **+$692 / 10,111 /
6.84c**, 3c **+$1,576 / 23,533 / 6.70c**, 4c **+$1,791 / 31,566 / 5.67c**.
The 4c arm is retained for capacity; the 3c result is a higher-edge but
lower-absolute alternative, not a new forward arm.

**2026-10-24 13:18 CST — 229s scheduled weather refresh, zero quote gaps:**
the weather daemon's next refresh started at 13:14:38 (20 minutes after the
previous refresh *completed*) and finished at 13:18:27, taking **229.4s**.
This is the slowest observed refresh so far (59.6s, 103.2s, then 229.4s).
q200 and d100 kept 60 distinct 30s quote cycles over the surrounding 30
minutes, with **max step 31s and 0 gaps >=90s**. The heartbeat report for all
15 official arms since `2026-10-24T04:30:47Z` remains **0 gaps / 0s**.
Latest complete snapshot: `data/weather/probs_1792819107.json` (13:18).
The weather subprocess can take minutes while the desks keep using the last
complete snapshot; no strategy parameter, official start, or gate changed.

13:22 CST read: q200 age 3.21h / 54 fills / realized +$4.54 / eq_mkt
−$56.01 / open $883; d100 1.75h / 35 fills / realized $0 / eq_mkt −$59.57 /
open $722. These remain early marks, far below the 120h gate.

The official start is the **first nonzero heartbeat quote**, recorded by
`scripts/watchdog.py` into `start.json` (and `first_quotes.json`). The seven
original arms recorded **2026-10-24T00:00:34Z** (08:00:34 CST); the queue arm
recorded **2026-10-24T02:09:43Z** (10:09:43 CST). `common_start_utc` is the
earliest anchor and `all_arms_live_utc` is the latest. Gates are per arm, never
from process start:

- original seven: 120h **2026-10-29T00:00:34Z**, 30d **2026-11-23T00:00:34Z**;
- queue arm: 120h **2026-10-29T02:09:43Z**, 30d **2026-11-23T02:09:43Z**.
- depth-cap arm: 120h **2026-10-29T03:37:32Z**, 30d **2026-11-23T03:37:32Z**.

Gates are unchanged from `PLAN.md`: 120h unit >= 3.83c, fills >= 200,
buy >= $2K, realized/eq_mkt > 0, real settlement coverage >= 95%,
maxDD < 25%; 30-day unit >= 4.0c, positive cohorts >= 55%, top-event profit
<= 25%. No mark-to-market substitution. `h12s4j300` (uncapped, historical
3.97c) and `h12s4j300c500` (event cap $500, historical 4.11c) are separate
capacity/risk A/Bs; neither has passed the 30-day gate.

Use `python3 scripts/forward_h12_gate.py` for a dry-run and add `--run` only
after each arm is 120h old. The runner parses carry_gate's verdict (which
exits 0 even on FAIL): PASS writes `.done`, FAIL writes `.fail`, and both are
terminal unless `--force` is used. The 09:30 CST checkpoint is only 1.5h old;
its `FAIL:fillsbuyunit` labels mean the sample is far below the 120h gate, not
that the arms have failed. All eight ledger audits reported 0 real mismatches,
0 stale replays, and 0 duplicate fill groups at the 10:12 CST check.

For a quick read-only table of every official arm, use
`python3 scripts/forward_h12_status.py`. It prints each arm's own first quote,
age, fills, realized, eq_mkt, open inventory, heartbeat age, and 120h/30d due
times; it never treats a short sample as a verdict.

**Live authority:** the queue arm is the decisive forward sample. A no-queue
arm passing the 120h/30d gate is necessary context but **not sufficient** for
real money.

**Volume-filter audit:** historical `pair_shadow_replay.py` used
`min_vol24=0`, while the live shadow default is 25. Both are now configurable.
A seven-window replay with the static latest universe volume produced
**identical fills and P&L** at 0 and 25, so the filter is not binding on the
selected conditions in this sample. A point-in-time volume history has still
not been reconstructed; do not overstate this as a full live-equivalence
proof.

**2026-10-24 13:25 CST — q200/d100 fill and ledger audit:** both ledgers are
**OK** (q200: 0 real mismatches / 0 stale / 0 duplicate fill groups, 6
rounding-only; d100: 0 / 0 / 0, 5 rounding-only). q200 has 54 fills: 49 NO
initiations plus 5 YES pair completions at 0.04-0.06; median size 15. NO
entry prices split 6 at 0.80-0.85, 5 at 0.85-0.90, 38 at 0.90-0.95. d100 has
35 NO fills, all with recorded touch depth <=60 shares (cap is 100), median
size 15. Reward-ceiling snapshot is **$36.61/day per arm** over four visible
markets, explicitly not counted in any gate or P&L. See FINDINGS §360.

**2026-10-24 13:27 CST — all 15 official ledgers re-audited:** 9 h12 + 6
forward3 arms are all **OK**: 0 real mismatches, 0 stale replay conditions,
and 0 duplicate fill groups in every arm. `h8l3j20` still reports the known
historical duplicate event group (print_ts 1792810641), but reconciliation
has no real mismatch; it is not a new incident. Rounding-only conditions
range 4–36 per arm and are harmless.

**2026-10-27 23:26 CST — independent s250 at-cap paper arm:** added
`shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095`.  It is the
s250 config with only `--low-pair-at-cap --low-pair-min-edge 0.03`; its state
is separate.  First nonzero quote **2026-10-27T15:26:42Z**; first observed
quote-plan parity was exact (4/4, 0 missing/extra).  This is a forward
execution A/B, not a replacement for s250 and not a PASS.  72h decision
point **2026-10-30T15:26:42Z**, 120h gate **2026-11-01T15:26:42Z**.

**2026-10-24 14:20 CST — eighth-window out-of-sample warning:** the calibrated
q200 replay for 10-21→22 (5,954-condition point-in-time allow-list) earned
**−$274 / −6.92c** on 196 fills, while no-cap was **−$263**. Coverage was
98.6%; two 200-share NO tail losses (SF 0.83 −$166, Miami 0.80 −$160) drove
the day. A 0.85 floor turned the day to +$80 but reduced the eight-window edge
to 4.68c; a low-band 67-share cap gave 4.40c. Neither is adopted. The seven
historical windows still total +$1,837 / 6.32c, but the eight-window total is
**+$1,563 / 4.73c / 7-of-8**. This is evidence to keep the 120h gate
unchanged, not a reason to change the running q200/d100 arms.
