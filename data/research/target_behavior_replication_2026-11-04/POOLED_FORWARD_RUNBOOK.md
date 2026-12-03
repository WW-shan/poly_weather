# Pooled Forward Extension Runbook

Production remains **NO-GO**. This runbook extends the frozen Stage-T
fresh-cheap taker branch with new target activity. It does not change signal
selection, execution, inventory, or evaluation gates.

## Frozen boundary

- existing 11-04 activity:
  `stage_t_forward_2026-11-04/activity_2026-11-04.jsonl`
- preregistration:
  `stage_t_forward_pooled_2026-11-04_11-05/PREREG.json`
- protocol: 30s delay, first causal book, 300s wait, ask + 1 tick,
  1c slippage cap, shared displayed depth, select-only inventory.
- existing gates: coverage >=95%, request coverage >=50%, fills >=100.

## 1. Freeze the new end time

Use a fixed UTC end time, not “now” repeatedly. Verify the books tape has
already reached that time:

```bash
stat -f '%Sm %z' -t '%Y-%m-%dT%H:%M:%SZ' data/tape/books.jsonl
tail -1 data/tape/books.jsonl | jq -r '.ts|tonumber|todate'
```

Do not run the extension if the book tape ends before the activity end.

## 2. Fetch a contiguous activity window

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/fetch_activity_window.py \
  --end <END_UTC> --hours 24 --pages 100 \
  --out <NEW_ACTIVITY> \
  --receipt <NEW_ACTIVITY>.receipt.json
```

Require `complete=true`, `cap_hit=false`, `cross_page_duplicate_count=0`,
and `global_timestamps_descending=true`.

## 3. Rebuild the on-chain lifecycle over the full pooled window

Use both the frozen 11-04 activity and the new activity:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_order_lifecycle_audit.py \
  --activity stage_t_forward_2026-11-04/activity_2026-11-04.jsonl \
  --activity <NEW_ACTIVITY> \
  --start-date 2026-11-04 --end-date <END_DATE> \
  --output-dir <NEW_LIFECYCLE>
```

Require:

- `unmapped_fills=0`;
- `per_fill_mismatched=0`;
- `group_vwap_mismatched=0`;
- `orders.jsonl` / `fills.jsonl` hashes recorded in the result.

## 4. Re-run the frozen copy evaluator

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_taker_order_copy_oos.py \
  --orders <NEW_LIFECYCLE>/orders.jsonl \
  --fills <NEW_LIFECYCLE>/fills.jsonl \
  --activity stage_t_forward_2026-11-04/activity_2026-11-04.jsonl \
  --activity <NEW_ACTIVITY> \
  --books data/tape/books.jsonl \
  --empty-books data/tape/books_empty.jsonl \
  --settled data/settled_cache.json \
  --universe data/tape/universe.json \
  --universe data/tape/universe_old.json \
  --universe-hist data/tape/universe_hist.jsonl \
  --start-date 2026-11-04 --end-date <END_DATE> \
  --output-dir <NEW_RESULT> \
  --delay-seconds 30 --max-book-wait 300 --max-book-age 300 \
  --fresh-window-seconds 3600 --primary-price 0.30 \
  --extra-ticks 1 --max-slippage 0.01
```

## 5. Status and independent audit

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_taker_forward_status.py \
  --result-dir <NEW_RESULT> --settled data/settled_cache.json \
  --output <NEW_RESULT>/FORWARD_STATUS.json

PYTHONDONTWRITEBYTECODE=1 python3 \
  data/research/cleanup_2026-11-05f/artifacts/audit_stage_t_result.py \
  --result-dir <NEW_RESULT> \
  --orders <NEW_LIFECYCLE>/orders.jsonl \
  --fills <NEW_LIFECYCLE>/fills.jsonl \
  --outcomes <CURRENT_VERIFIED_OUTCOMES> \
  --output <NEW_RESULT>/AUDIT.json
```

## 6. Decision rule

Do not lower the gates and do not add a price, concentration, or
outcome-availability filter. If coverage <95% or fills <100, the result is
`DATA_BLOCKED`. If the sample is fully settled and still negative, record
`REJECTED`; if positive, keep it exploratory until fee stress and CI checks
pass. Never promote from a partially settled sample.
