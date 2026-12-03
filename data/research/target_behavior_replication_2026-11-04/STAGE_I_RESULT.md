# Stage I Result — FIFO Queue-Ahead Dynamic Quote Replay

- **Date:** 2026-11-04
- **Status:** preregistered exploratory execution replay; not promotable.
- **Verdict:** **REJECTED** at the primary base-case gate.
- **Production:** NO-GO.
- **Protocol:** `STAGE_I_PROTOCOL.md`
- **Primary artifact:** `stage_i_fifo_queue_quote_2026-10-14_21/`
- **Reproducer:** `scripts/target_queue_maker_replay.py`
- **Tests:** `scripts/test_target_queue_maker_replay.py`

## 1. Question

Stage G/H used a fixed 25% print haircut. Stage I replaced it with a conservative
FIFO queue-ahead model:

> our order sits behind the displayed best-bid depth; a print first consumes
> that queue ahead; we fill only the excess.

This is the closest public-data approximation to the missing account-level
queue position.

## 2. Primary result

| metric | value |
|---|---:|
| source first-buy conditions | 2,333 |
| conditions with any causal book | **1,934 / 2,333 = 82.9%** |
| quote updates | 237,336 |
| filled quote events | **4,714** |
| filled source conditions | **1,367 / 2,333 = 58.6%** |
| events with fills | **376 / 431** |
| BUY cost | $10,530.51 |
| BUY shares | 22,244.01 |
| MERGE / BUY shares | 27.5% |
| CONVERSION actions | 177 |
| settlement coverage | 100.0% |
| top-5 event share | 14.9% |
| peak event capital | $99.47 |
| net worst | **-$177.15** |
| unit edge | **-0.796c/share** |
| event bootstrap 95% net | **[-$1.02, +$0.14]** |

The fill-count, book-coverage, and settlement-coverage gates passed. The
economic gate failed: net is negative and the event CI crosses zero.

## 3. Comparison

| protocol | fills | net | unit edge | event CI95 |
|---|---:|---:|---:|---:|
| Stage G 25% haircut, dynamic | 15,522 | -$143.11 | **-0.338c** | [-$1.15, +$0.45] |
| Stage H inventory-aware, 25% haircut | 10,957 | -$239.11 | -0.850c | [-$0.88, -$0.24] |
| Stage I FIFO queue-ahead, dynamic | 4,714 | **-$177.15** | **-0.796c** | [-$1.02, +$0.14] |

The FIFO model cuts fills by about 70% versus Stage G and makes unit economics
worse. The remaining fills are not a benign subsample; they are adversely
selected.

## 4. Protocol stop

The primary base case is negative. Per the frozen protocol, no queue-ahead
fraction, delay, refresh, offset, fee, or date tuning was run, and no later-date
extension was attempted.

## 5. Interpretation

### Supported

1. The Stage D/E/G/H losses were not caused only by an optimistic 25% haircut.
2. A conservative displayed-depth queue model still produces negative
   economics.
3. Public prints alone cannot establish the target's queue priority; the
   remaining fills under a conservative queue are adversely selected.

### Not supported

- no claim that a different queue-ahead fraction would create edge;
- no claim that the target's hidden/account-level queue is replicated;
- no claim that MERGE or CONVERSION is alpha;
- no authorization for paper or live trading.

## 6. Decision

**Reject Stage I.** The public-tape-only target execution replication family is
now formally exhausted:

- taker copy;
- maker copy;
- target-price maker;
- static two-sided maker;
- dynamic two-sided maker;
- inventory-aware dynamic maker;
- FIFO queue-ahead dynamic maker.

All fail after fees or at the base case, and the best variant still has a
non-positive CI. The next valid work requires order-lifecycle/account data or a
different target layer, not another public-print-only parameter.

## 7. Reproduce

```bash
python3 scripts/target_queue_maker_replay.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --prints data/tape/gt.jsonl --prints data/tape/trades.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_i_fifo_queue_quote_2026-10-14_21 \
  --delay-seconds 30 --max-wait 28800
```
