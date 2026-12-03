# Stage H Result — Inventory-Aware Dynamic Two-Sided Quote Replay

- **Date:** 2026-11-04
- **Status:** preregistered exploratory execution replay; not promotable.
- **Verdict:** **REJECTED** at the primary base-case gate.
- **Production:** NO-GO.
- **Protocol:** `STAGE_H_PROTOCOL.md`
- **Primary artifact:** `stage_h_inventory_aware_quote_2026-10-14_21/`
- **Reproducer:** `scripts/target_inventory_maker_replay.py`
- **Tests:** `scripts/test_target_inventory_maker_replay.py`

## 1. Question

Stage G refreshed quotes on every book update but always reset each side to a
full target-size quote. Stage H added inventory feedback:

- each side is capped at one target-size lot of current open inventory;
- Stage C MERGE/CONVERSION is applied immediately after every fill;
- the next book update re-quotes only the remaining allowed size.

The question was whether inventory-aware sizing converts Stage G's near-zero
result into a positive one.

## 2. Primary result

| metric | value |
|---|---:|
| source first-buy conditions | 2,333 |
| conditions with any causal book | **1,934 / 2,333 = 82.9%** |
| quote updates | 238,387 |
| filled quote events | **10,957** |
| filled source conditions | **1,690 / 2,333 = 72.4%** |
| events with fills | **387 / 431** |
| BUY cost | $14,142.08 |
| BUY shares | 28,120.02 |
| MERGE / BUY shares | 38.6% |
| CONVERSION actions | 642 |
| settlement coverage | 100.0% |
| top-5 event share | 11.2% |
| peak event capital | $41.88 |
| net worst | **-$239.11** |
| unit edge | **-0.850c/share** |
| event bootstrap 95% net | **[-$0.88, -$0.24]** |

The economic gate failed: net is negative and the entire event CI is below
zero.

## 3. Comparison

| protocol | fills | BUY shares | net | unit edge | event CI95 |
|---|---:|---:|---:|---:|---:|
| Stage F static two-sided, 8h | 1,360 | 6,962.84 | -$158.77 | -2.28c | [-$0.88, -$0.10] |
| Stage G dynamic two-sided, book refresh | 15,522 | 42,311.69 | -$143.11 | **-0.338c** | [-$1.15, +$0.45] |
| Stage H inventory-aware dynamic | 10,957 | 28,120.02 | **-$239.11** | **-0.850c** | [-$0.88, -$0.24] |

Stage H reduced fills and peak capital versus Stage G, but made unit economics
worse. The one-lot cap cut both favorable and unfavorable fills; it did not
create an edge.

## 4. Protocol stop

The primary base case is negative. Per the frozen protocol, no fee stress,
cap-grid search, quote-offset tuning, fill-haircut tuning, or later-date
extension was run.

## 5. Interpretation

### Supported

1. Inventory-aware sizing is not sufficient to make the public-print execution
   replay profitable.
2. Lower capital and higher merge ratio do not imply a better unit edge.
3. Stage G's dynamic refresh is the best variant in this family, but it remains
   negative and its event CI crosses zero.

### Not supported

- no claim that a different inventory cap would create a durable edge;
- no claim that the target's private inventory policy is replicated;
- no claim that queue position or cancel/replace is replicated;
- no claim that MERGE or CONVERSION is alpha;
- no authorization for paper or live trading.

## 6. Decision

**Reject Stage H.** The public-tape-only quote-replay family is now exhausted:
static quoting, target-price quoting, two-sided quoting, dynamic refresh, and
inventory-aware sizing all fail. Do not tune another cap or refresh interval on
this sample.

The next valid work is order-lifecycle/queue data or a different target layer
(selection/residual behavior), not another public-print-only quote variant.

Stage I subsequently tested a conservative FIFO queue-ahead model and was also
rejected: net **-$177.15**, unit edge **-0.796c/share**. See
`STAGE_I_RESULT.md`.

## 7. Reproduce

```bash
python3 scripts/target_inventory_maker_replay.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --prints data/tape/gt.jsonl --prints data/tape/trades.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_h_inventory_aware_quote_2026-10-14_21 \
  --delay-seconds 30 --fill-fraction 0.25 --max-wait 28800
```
