# Stage G Result — Dynamic Two-Sided Quote Replay

- **Date:** 2026-11-04
- **Status:** preregistered exploratory execution replay; not promotable.
- **Verdict:** **REJECTED** at the primary base-case gate.
- **Production:** NO-GO.
- **Protocol:** `STAGE_G_PROTOCOL.md`
- **Primary artifact:** `stage_g_dynamic_two_sided_quote_2026-10-14_21/`
- **Reproducer:** `scripts/target_dynamic_maker_replay.py`
- **Tests:** `scripts/test_target_dynamic_maker_replay.py`

## 1. Question

Stage F showed that static 8-hour two-sided quotes lose. Stage G tested whether
cancel/replace on every causal book update changes the economic sign.

The target still supplies the selected condition, first-entry time, and first
size. The observed first side is ignored. We quote both YES and NO at the
current best bid and refresh on every book snapshot.

## 2. Protocol

- sample: 2026-10-14..21;
- 2,333 source first-buy conditions;
- 431 source events;
- quote start: target signal time + 30 seconds;
- quote price: current best bid on both sides;
- quote size: target first size per side;
- quote refresh: every causal book update;
- maximum quote lifetime: 8 hours;
- fill source: direct SELL and complement BUY prints;
- fill haircut: 25% of each public print;
- no account-level queue position;
- inventory: Stage C MERGE/CONVERSION rules applied after fills;
- fees: zero base.

Data coverage:

| metric | value |
|---|---:|
| conditions with any causal book update | **1,934 / 2,333 = 82.9%** |
| conditions with initial book within 300s | 1,051 / 2,333 = 45.0% |
| book rows loaded | 239,168 |
| print rows loaded | 37,527 |
| quote updates | 237,336 |

The any-book coverage is the relevant data gate because the dynamic policy can
start quoting on the first later book update. Initial-book coverage is reported
separately and is not used to classify the final result.

## 3. Primary result

| metric | value |
|---|---:|
| filled quote events | **15,522** |
| filled source conditions | **1,719 / 2,333 = 73.7%** |
| events with fills | **387 / 431** |
| BUY cost | $18,089.72 |
| BUY shares | 42,311.69 |
| MERGE / BUY shares | 29.6% |
| CONVERSION actions | 616 |
| settlement coverage | 100.0% |
| top-5 event share | 17.0% |
| peak event capital | $70.18 |
| net worst | **-$143.11** |
| unit edge | **-0.338c/share** |
| event bootstrap 95% net | **[-$1.15, +$0.45]** |

The economic gate failed: net is negative and the event CI crosses zero.

## 4. Correction note

The first Stage G run reported `book_coverage = 45.0%` and therefore labeled
the result `DATA_BLOCKED`. That metric counted only conditions with an initial
book at the quote start. The dynamic strategy can start on a later book update,
so the correct data coverage is any causal book update in the window:
**1,934 / 2,333 = 82.9%**. The economic result did not change after this
correction; the final verdict is **REJECTED**, not DATA_BLOCKED.

## 5. Comparison with Stage F

| protocol | fills | net worst | unit edge | event CI95 |
|---|---:|---:|---:|---:|
| Stage F static two-sided, 8h | 1,360 | **-$158.77** | **-2.28c** | [-$0.88, -$0.10] |
| Stage G dynamic two-sided, book refresh | 15,522 | **-$143.11** | **-0.338c** | [-$1.15, +$0.45] |

Dynamic refresh improves unit economics substantially, but not enough to reach
a positive sign. It also increases fill count by more than 10x, so the result
is not a simple capacity artifact.

## 6. Protocol stop

The primary base case is negative. Per the frozen protocol, no fee stress,
quote-offset tuning, fill-haircut tuning, inventory cap, or 2026-10-22..24
extension was run.

## 7. Interpretation

### Supported

1. Static stale quotes were a real part of the Stage F loss.
2. Dynamic refresh reduces the loss from **-2.28c** to **-0.338c** per share.
3. Even with 15,522 fills, 82.9% any-book coverage, 100% settlement coverage,
   low concentration, and low peak capital, the sign remains negative.

### Not supported

- no claim that dynamic quoting is a durable edge;
- no claim that the target's queue position or cancel/replace policy is
  replicated;
- no claim that MERGE or CONVERSION is alpha;
- no authorization for paper or live trading.

## 8. Next valid work

The next distinct mechanism is **inventory-aware quote sizing**: stop quoting a
side when its unmatched inventory reaches a pre-registered cap, and let Stage C
merge/conversion reduce inventory before re-quoting. That is a new mechanism,
not a parameter tweak to Stage G. It must be preregistered separately and
evaluated on a new run.

Stage H subsequently ran that mechanism and was rejected: net **-$239.11**,
unit edge **-0.850c/share**, worse than Stage G. See `STAGE_H_RESULT.md`.

## 9. Reproduce

```bash
python3 scripts/target_dynamic_maker_replay.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --prints data/tape/gt.jsonl --prints data/tape/trades.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_g_dynamic_two_sided_quote_2026-10-14_21 \
  --delay-seconds 30 --fill-fraction 0.25 --max-wait 28800
```
