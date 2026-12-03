# Stage AE Pending Order Observability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and run a read-only 60-minute probe that detects target-owned CTFExchange `matchOrders` transactions in Polygon's pending block and measures paired pre/post-inclusion five-share copyability.

**Architecture:** One focused probe module decodes pending full blocks through existing `ctf_match_calldata` and `target_match_calldata_audit`, stores raw transactions/books/receipts, and resolves each event after mining. A separate audit module independently re-decodes raw inputs, verifies receipts and target fills, and recomputes the summary.

**Tech Stack:** Python 3.11 standard library, `curl` through the existing SOCKS proxy for Polygon JSON-RPC, existing CLOB helpers, JSONL artifacts, pytest.

**Spec:** `data/research/target_behavior_replication_2026-11-04/STAGE_AE_PENDING_ORDER_OBSERVABILITY_PROTOCOL.md`

## Global Constraints

- Read-only: no wallet key, signing, order submission, cancellation, leverage, or real money.
- Production remains **NO-GO**.
- Record every target-owned pending order; do not filter by outcome/PnL.
- Copyability is fixed at 5 shares, 1c adverse, best level plus one tick.
- Pending-event dedupe key is `transaction_hash + target_order_hash + role`.
- Raw transaction, book snapshot, receipt, and target fill evidence must be saved for offline audit.
- Existing recorder/sweeper/watchdog processes must not be stopped or restarted.

## Review Focus

- A pending block with transaction hashes only rather than full objects must fail closed, not silently produce zero events.
- A target taker order must not be confused with a counterparty taker fill.
- A pending transaction that reverts must not be counted as a verified target fill.
- Repeated pending blocks must not duplicate the same target order event.
- A book fetched after mining must not be mislabeled as pre-inclusion.

---

### Task 1: Pure pending-event decoding and book metrics

**Files:**
- Create: `scripts/target_pending_order_observation.py`
- Create: `scripts/test_target_pending_order_observation.py`

**Interfaces:**
- Consumes: `ctf_match_calldata.decode_match_orders_calldata(calldata) -> dict`; `target_match_calldata_audit.find_target_order(...)`.
- Produces: `target_orders_in_decoded(decoded, target) -> list[dict]`; `pending_event_key(event) -> tuple`; `book_execution(book, side, target_price, *, size=5.0, max_slippage=.01) -> dict`.

- [ ] **Step 1: Write failing tests** for target maker/taker identification, multiple target maker orders, order-price and filled-share arithmetic, buy/sell book depth, one-tick adverse pricing, and dedupe-key identity.
- [ ] **Step 2: Run the focused tests and confirm they fail because the module/functions do not exist.**
- [ ] **Step 3: Implement only the pure functions.**
- [ ] **Step 4: Run `pytest -q scripts/test_target_pending_order_observation.py` and require all tests to pass.**

### Task 2: Pending block, raw evidence, and receipt reconciliation

**Files:**
- Modify: `scripts/target_pending_order_observation.py`
- Modify: `scripts/test_target_pending_order_observation.py`

**Interfaces:**
- Produces: `extract_pending_target_events(block, *, target, exchange, token_map, detected_ts) -> list[dict]`; `resolve_mined_event(raw_tx, receipt, block, *, target, exchange, post_book, post_detected_ts) -> dict`; `summarize_events(events, *, run_meta) -> dict`.

- [ ] **Step 1: Write failing tests** for full-vs-hash-only pending blocks, raw target order extraction, successful receipt/target `OrderFilled` reconciliation, revert rejection, and summary partitioning.
- [ ] **Step 2: Run the focused tests and confirm the expected failures.**
- [ ] **Step 3: Implement extraction, receipt reconciliation, and summary with no order execution.**
- [ ] **Step 4: Run the focused tests and require all tests to pass.**

### Task 2b: Mined-range completeness scan

**Files:**
- Modify: `scripts/target_pending_order_observation.py`
- Modify: `scripts/test_target_pending_order_observation.py`

**Interfaces:**
- Produces: `scan_target_order_fills(rpc_call, start_block, end_block, *, target, exchange) -> list[dict]`; `summarize_pending_coverage(mined_fills, events) -> dict`.

- [ ] **Step 1: Write failing tests** for deduplicating target maker `OrderFilled` logs by tx/order and distinguishing pending-observed from pending-missed target fills.
- [ ] **Step 2: Run the focused tests and confirm the expected failures.**
- [ ] **Step 3: Implement the mined-range log scan and coverage reconciliation.**
- [ ] **Step 4: Run the focused tests and require all to pass.**

### Task 3: Live 60-minute runner and artifact writer

**Files:**
- Modify: `scripts/target_pending_order_observation.py`
- Modify: `scripts/test_target_pending_order_observation.py`

**Interfaces:**
- Produces: `run_probe(*, minutes, interval, output_dir, rpc_url, proxy, max_events) -> dict`; CLI `--minutes --interval --output-dir --rpc-url --proxy --max-events --asset-index`.

- [ ] **Step 1: Write a failing test** showing that first observation is persisted before post-mining enrichment and that raw transaction/book/receipt files are written exactly once.
- [ ] **Step 2: Run the test and confirm it fails.**
- [ ] **Step 3: Implement the polling loop, pending-block dedupe, CLOB book fetch, receipt polling, and final artifact hashes.**
- [ ] **Step 4: Run the focused test suite.**

### Task 4: Independent audit

**Files:**
- Create: `scripts/audit_target_pending_order_observation.py`
- Create: `scripts/test_audit_target_pending_order_observation.py`

**Interfaces:**
- Produces: `reconcile_output(result, events, raw_txs, receipts) -> dict`; `audit(out_dir, output=None) -> dict`.

- [ ] **Step 1: Write failing tests** that pass a synthetic clean artifact, reject a corrupted target price, reject a receipt without target fill, reject a post-book mislabeled as pre-book, and detect duplicate event keys.
- [ ] **Step 2: Run the tests and confirm the expected failures.**
- [ ] **Step 3: Implement the independent re-decode and recomputation audit.**
- [ ] **Step 4: Run the audit tests.**

### Task 5: Run the fixed 60-minute probe

**Files:**
- Create: `data/research/target_behavior_replication_2026-11-04/stage_ae_pending_order_observability_<UTCstamp>/`

- [ ] **Step 1: Launch the probe exactly per the protocol with `--minutes 60`.**
- [ ] **Step 2: While it runs, verify collector PIDs and tape freshness; do not restart collectors.**
- [ ] **Step 3: Run the independent audit and require `ok: true`.**
- [ ] **Step 4: Write `STAGE_AE_RESULT.md`, update the target package README and top-level README, and explicitly state whether observed lead time is operationally usable.**
- [ ] **Step 5: Run focused tests, full regression, `compileall`, `git diff --check`, artifact SHA-256 verification, and `verdict_preflight.py`; remove regenerable caches afterward.**
