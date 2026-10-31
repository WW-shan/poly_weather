> **Correction (2026-11-01):** this run did not enforce the frozen 24-hour entry window and used a 300s book age. It is preserved as historical evidence. The prereg-consistent rerun is in `RESULTS_ENTRY_GATE_BOOKAGE_FIX.md` and gives net **+$4.84**, not the value below. See `CORRECTION_README.md`.

# Event-Range Pair-Assembly Pilot: Post-Run Analysis

- **Run:** one frozen configuration, prereg `29e772615e9333f83db85418478e13afa8bf3ea79dad5ccf5db77b4a0084e527`.
- **Scope:** 41 eligible highest-temperature events, 1,895 accepted fills.
- **Data:** `data/target_events/*.json`, `data/tape/books.jsonl`, `data/tape/gt.jsonl`, `data/tape/trades.jsonl`, `data/settled_cache.json`.
- **Status:** research-only pilot; production remains **NO-GO**.

## 1. Verdict

**The pilot failed the preregistered continuation rule on net P&L.**

The mechanical pair-assembly layer worked:

- pair completion: **79.0%**;
- merge / buy shares: **43.6%**;
- median pair cost: **0.972**;
- pair lock: **+$136.29**;
- peak aggregate open cost: **$301.83** (below the $500 cap).

But the residual layer erased the lock:

- residual P&L: **−$140.81**;
- net P&L: **−$4.52**;
- unit edge: **−0.057c/share**;
- event-bootstrap 95% CI: **[$−53.34, +$45.67]**;
- winner in selected range: **41/41 = 100%**.

This is not a profitable strategy result. It is a clean diagnostic: **pair assembly is not the bottleneck; residual selection is.**

## 2. Preregistered continuation rule

| rule | required | observed | result |
|---|---:|---:|---|
| eligible events | >=30 | 41 | pass |
| fills | >=100 | 1,895 | pass |
| pair completion | >=50% | 79.0% | pass |
| merge / buy | >=15% | 43.6% | pass |
| net P&L | >0 | −$4.52 | **fail** |
| top-5 event share | <50% | n/a (net <=0) | **fail/undefined** |

The pilot is therefore **STOP / INCONCLUSIVE**, not a promotion candidate.

## 3. Pair lock vs residual

| component | value |
|---|---:|
| merge lock | +$136.29 |
| residual P&L | −$140.81 |
| net | −$4.52 |

The two components nearly cancel. The pair lock is **+3.94c per merged share**; the residual loss is **−13.87c per residual share** on 1,015 residual shares. A better residual policy is worth far more than another 1c change in the entry band.

## 4. Residual breakdown

| residual side | conditions | cost | P&L |
|---|---:|---:|---:|
| NO residual | 63 | $213.91 | −$73.91 |
| YES residual | 140 | $96.90 | −$66.90 |
| first YES | 121 | $157.54 | −$82.54 |
| first NO | 82 | $153.27 | −$58.27 |
| winner YES | 41 | $112.23 | −$82.23 |
| winner NO | 162 | $198.58 | −$58.58 |

The loss is broad across events and sides, not a single tail event. That makes it more likely to be a structural residual-selection problem than one bad weather outcome.

## 5. Date split

| event date | fills | merge lock | residual | net |
|---|---:|---:|---:|---:|
| 2026-10-15 | 213 | +$14.59 | −$0.98 | +$13.61 |
| 2026-10-23 | 837 | +$58.22 | −$73.04 | −$14.81 |
| 2026-10-24 | 845 | +$63.47 | −$66.79 | −$3.32 |

The 10-15 slice is positive, but the larger 10-23/24 slices are negative. The sample is too small and regime-dependent to claim a stable edge.

## 6. The winner-in-range result changes the target interpretation

The market-implied top-5 contiguous range included the eventual winner in **41/41** pilot events. The target's lifecycle report also found **392/392** winner inclusion.

This means the target's 100% winner centrality is **not unique evidence of proprietary weather skill**. A decision-time market-implied range can achieve the same coverage in this pilot. The target's likely differentiator is not simply picking the right temperature range; it is:

- conversion-aware residual reshaping;
- which residual side to keep;
- when to merge;
- queue/fill selection;
- capital recycling.

This is a major correction to the earlier “target must have a weather nowcast edge” hypothesis.

## 7. Why conversion matters

The target uses conversion in **388/392** lifecycle events, and at least **31.75%** of conditions show conversion-supported merge evidence. Our pilot does not model conversion at all.

Without conversion, the strategy holds whatever residual the direct BUY path leaves behind. The target can reshape that residual into a different YES/NO inventory vector before settlement. This is the most plausible explanation for why the target's residual is positive in some samples while our direct-BUY residual is negative.

The next experiment must therefore be **conversion-aware**, not another price-band sweep.

## 8. What not to do

- Do not lower the pair cap or widen the range to chase the pilot's positive events.
- Do not add a static NO band based on this pilot.
- Do not treat the 10-15 positive slice as an OOS result.
- Do not call the pilot profitable because pair lock is positive.
- Do not proceed to live or 30-day promotion.

## 9. Next research steps

1. Decode conversion index sets for the 41 pilot events.
2. Build an event inventory ledger with conversion, merge, redeem, and residual state.
3. Re-run the same frozen range/pair policy with conversion-aware inventory.
4. Add a decision-time residual-selection model, but validate it on event-level holdout.
5. Only after conversion-aware evidence, consider a forward paper pilot.

## 10. Limitations

- Book coverage is partial; 41 events passed the 70% gate, not the full universe.
- Fill simulation is print-through, not queue-accurate.
- No fees, queue position, cancellation, or account-confirmed fills.
- No conversion model in this run.
- The result is a pilot, not a production gate.
