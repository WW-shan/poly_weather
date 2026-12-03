# Target Behavior Replication — Authoritative Research Status

- **As of:** 2026-11-06T12:26:00Z
- **Target:** `0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D`
- **Production:** **NO-GO / no real money / no leverage**
- **Orders submitted:** **0**
- **Live-account orders signed:** **0**
- **Purpose:** prevent stale or rejected experiments from being revived as if
  they were current evidence.
- **Execution state:** **PAUSED** on 2026-11-06T12:26:00Z; no collector,
  watchdog, paper probe, or backtest is running.
- **Evidence snapshot:** settlement and paper values below were last refreshed
  at 2026-11-06T01:17Z. This document records their state; it does not claim a
  new network refresh after the pause.

## 1. Current verdict

The observable behavior is substantially reconstructed:

- the target is a ladder-selecting, conversion-heavy pair-assembly desk;
- the maker branch dominates fills;
- pair completion develops over tens of minutes, primarily maker-to-maker;
- selection is contiguous and mostly top-k by decision-time YES mid;
- MERGE and CONVERSION are inventory operations, not standalone alpha;
- residual/tail selection drives most of the headline historical PnL.

The execution path is **not** reconstructed:

- exact `k` selection is unsolved;
- first-leg side is not causally predicted by pre-trade mid;
- maker placements, cancels, replaces, and queue priority are not public;
- the residual selection that produces most of the target's profit is not
  causally identified.

No strategy has passed an independent forward economics test.

**Execution pause:** as of **2026-11-06T12:26:00Z**, research execution is
paused. Do not restart recorders, collectors, watchdogs, or paper probes until
the user explicitly resumes the goal.

## 2. Active evidence clocks

| branch | state | current evidence | next action |
|---|---|---|---|
| Stage T single-day frozen forward | `DATA_BLOCKED` | 82 fills / 1,043.7042 shares; 32/39 settled; resolved PnL **-$0.6079**; net worst/best **-$24.4338 / +$369.4095** | wait for remaining 7 official outcomes |
| Stage T pooled frozen forward | `DATA_BLOCKED` | 92 fills / 1,155.3742 shares; 33/41 settled; resolved PnL **-$2.1099**; net worst/best **-$30.1302 / +$428.6132** | wait for remaining 8 official outcomes |
| Stage AI visible-signal paper subset | `PNL_PENDING` | 58 fills / 290 shares / $161.96728 all-in; 0/40 conditions closed at 2026-11-06T01:17Z | rerun settlement refresh after markets close |
| Stage AI full-target interpretation | **INVALIDATED** | pending observer covered 398/819 = 48.60% of target fill rows | never use for full target economics |
| Stage AJ behavior denominator | **COMPLETE / AUDITED** | 819 fills / 788 orders / 241 conditions; 0 decode errors; 28/28 audit | reference denominator only; no PnL claim |
| old target-like v4 30-day arm | **INVALIDATED** | post-freeze code hashes changed; contract unverifiable | do not restore or emit PASS/FAIL |
| Stage AL chain-observed paper copy | **INVALIDATED LAUNCH** | 2026-11-06T01:34Z background child PID 95109 exited before any signal; 0-byte log | do not use this artifact |
| Stage AL chain-observed paper copy (retry) | **DATA_INCOMPLETE** | process stopped at **2026-11-06T02:11:03Z**; 104 signals / 20 paper fills / 100 shares / **$45.645** notional / **$0.79957** fees; 89 txs / 40 conditions; 79 slippage, 4 cache-not-ready, 1 insufficient-depth; no `SUMMARY.json` or final manifest | do not use as complete forward evidence; only a fresh preregistered run after research resumes can replace it |

## 3. Closed behavioral findings

| area | result | status |
|---|---|---|
| target ladder range contiguous | 95.3% of events | supported |
| median selected buckets | 5; mostly 4–6 | supported |
| target range mass coverage | median 97.4% of available YES mass | supported |
| top-k with target's own `k` | 69.6% exact, IoU 0.883, target coverage 92.3% at >=50% book coverage | supported descriptive |
| causal `k` model | validation exact 18.2%; constant k=5 17.4% | closed negative |
| first-leg side from pre-trade mid | 50.9% match on covered rows | closed; fill-outcome interpretation preferred |
| first-leg size | median 5 shares | supported |
| first-leg timing | median ~39.8h before resolution; 75.9% in 24–48h | supported |
| direct opposite completion | 76.45% in primary lifecycle sample | supported |
| conversion selected-bucket share | 100% of post-conversion merges | supported |
| Stage C conditional action replay | 99.8% action type, 91.1% MERGE exact, 83.4% conversion bit exact | supported conditional, not PnL |
| Stage AJ pair path | 42/57 maker→maker; median first-to-opposite 3,744s | supported |

## 4. Closed execution branches

Do not rerun these on the same overlapping public-tape samples without a new
identifiable data source or a materially different preregistered mechanism.

| branch | result | why closed |
|---|---:|---|
| unfiltered taker copy after target fill | early **-$280.89**, late +$239.18 but not promotable | sign flips across non-overlapping windows |
| maker copy at current best bid | **-$1,101.97** | delayed public-print fill model negative |
| target-price one-sided maker quote | **-$799.30**; 100% capture **-$869.14** | even implausible capacity upper bound negative |
| static two-sided quote | **-$158.77**, CI entirely below zero | quote presence alone insufficient |
| dynamic two-sided quote | **-$143.11** | cancel/replace via snapshots not enough |
| inventory-aware dynamic quote | **-$239.11** | tighter inventory did not recover edge |
| FIFO queue-ahead quote | **-$177.15** | queue haircut does not reveal target priority |
| event-level top-5 ladder | **-$46.75** / **-$148.99** | fixed top-5 is not target `k` and OOS CI negative |
| target-price paired maker | **-$81.15**, CI below zero | copying pair price without queue/selection fails |
| maker-only target-price quote after corrected roles | maker **-$1.512**, taker **-$1.751** | select-only control identical; MERGE/CONVERSION not cause |
| broad target maker/taker action economics | all broad branches net-worst negative | target's realized path is not a copyable signal |
| merge-only / conversion-only strategy | rejected repeatedly | operation is not alpha; selected residual is missing |
| exact public maker lifecycle reconstruction | **not possible** | official order lookup/user stream require account authentication |

## 5. Forward status that must not be misread

### Stage T

Resolved-only results are partial diagnostics, not final strategy returns.
The unresolved tail dominates the full worst/best range. Do not tune signal,
delay, price, size, slippage, side, or inventory on this partial sample.

### Stage AI visible subset

The 58 paper fills are the set the live pending observer could actually see and
act on. They are a valid object for visible-subset execution research, but they
do **not** represent the target's full 819-fill behavior. The subset's missing
fills are transaction-shaped and selection-biased.

### Stage AI full target

Remains invalidated even though the later independent auditor passes 65/65 on
the artifact structure. Audit correctness does not repair 48.60% coverage.

## 6. Reproducible audit entry points

- Behavior denominator:
  `scripts/target_behavior_denominator.py`
- Independent denominator auditor:
  `scripts/audit_target_behavior_denominator.py`
- Forward resolved/unresolved attribution:
  `scripts/target_forward_resolution_attribution.py`
- Persistent independent attribution auditor:
  `scripts/audit_target_forward_resolution_attribution.py`
- Stage AI visible-subset settlement refresh:
  `scripts/target_paper_copy_settlement_refresh.py`
- Independent visible-subset settlement auditor:
  `scripts/audit_target_paper_copy_settlement_refresh.py`

## 7. Next admissible work

1. Finish official settlements for Stage T and Stage AI visible subset.
2. If Stage T remains negative, mark the branch **REJECTED**, not DATA_BLOCKED.
3. Do not promote a positive tail event or a small positive inventory-context
   cell without a new independent forward sample.
4. For exact target-maker replication, obtain target order lifecycle/queue data;
   public REST/WebSocket APIs do not provide it.
5. If continuing without that data, the only admissible new branch is an
   explicitly approximate passive pair-quoting model with:
   - a frozen selection rule;
   - causal book state only;
   - at most one tick of price improvement;
   - a queue/fill model that matches live implementation;
   - a new non-overlapping forward sample.
6. No new 30-day arm is justified until its selection and queue rules are
   frozen and its prior test has a terminal result.

## 8. Do-not-revive list

- 27-arm static NO/price-band sweep;
- old target v4 30-day arm;
- merge-only or conversion-only “risk-free” strategy;
- fixed top-5 as if it were the target's range rule;
- pending-feed coverage as if it were full target coverage;
- Stage AH runs with stale RTT or collector changes;
- any parameter/filter selected after inspecting partial settlements.

Production remains **NO-GO**.
