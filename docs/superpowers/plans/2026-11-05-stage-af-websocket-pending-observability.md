# Stage AF WebSocket Pending Observability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and run a read-only 60-minute WebSocket full-transaction pending-order probe concurrently with the Stage AE HTTP control, then independently compare both channels on the same mined target orders.

**Architecture:** A new async WebSocket probe imports the audited Stage AE pure decoding/book helpers and emits the same artifact schema, adding explicit transport metadata. The unchanged Stage AE probe runs beside it as a same-window control. A separate comparison module audits both outputs, aligns their common block range, verifies identical mined denominators, and reports coverage/copyability differences.

**Tech Stack:** Python 3.11, `asyncio`, installed `websockets` 15.0.1, existing `curl` JSON-RPC/CLOB helpers, JSONL artifacts, pytest.

**Spec:** `data/research/target_behavior_replication_2026-11-04/STAGE_AF_WEBSOCKET_PENDING_OBSERVABILITY_PROTOCOL.md`

## Global Constraints

- Read-only: no keys, signing, order submission, cancellation, leverage, or real money.
- Keep every target event; add no price, depth, role, leg, size, or PnL gate.
- Use `eth_subscribe("newPendingTransactions", true)` and require full transaction objects.
- Preserve the Stage AE five-share, best-level, one-tick, one-cent copyability rule.
- Match the existing Stage AE artifact schema so its independent audit remains reusable.
- Do not stop or restart recorder/sweeper/watchdog.
- Production remains **NO-GO**.

## Review Focus

- A hash-only WebSocket message must fail closed, not silently become zero events.
- A reconnect must not duplicate a target event or overwrite its first-seen time.
- Receipt polling must not label a book fetched after receipt as pre-inclusion.
- The live raw transaction must be persisted once and independently re-decoded by the audit.
- The HTTP and WebSocket denominators must match exactly over the common block range.

---

### Task 1: WebSocket message normalization and injection boundaries

**Files:**
- Create: `scripts/target_ws_pending_order_observation.py`
- Create: `scripts/test_target_ws_pending_order_observation.py`

**Interfaces:**
- Produces: `extract_ws_target_events(tx, *, token_map, observed_ts, target=TARGET_WALLET, exchange=CTF_EXCHANGE) -> list[dict]`
- Produces: `ws_subscribe_request(request_id=1) -> dict`
- Produces: `validate_ws_subscription_result(message) -> str`

- [ ] **Step 1: Write failing tests** for full-transaction extraction, hash-only rejection, wrong-exchange/selector filtering, target maker/taker decoding, and subscription error handling.
- [ ] **Step 2: Run the focused tests and confirm the expected failures.**
- [ ] **Step 3: Implement only normalization, filtering, and subscription-message validation.**
- [ ] **Step 4: Run `pytest -q scripts/test_target_ws_pending_order_observation.py` and require all tests to pass.**

### Task 2: Async live loop and Stage-AE-compatible artifacts

**Files:**
- Modify: `scripts/target_ws_pending_order_observation.py`
- Modify: `scripts/test_target_ws_pending_order_observation.py`

**Interfaces:**
- Produces: `run_probe(*, minutes, output_dir, ws_url, rpc_url, proxy, max_events, asset_index, websocket_connect_fn=None, rpc_call_fn=None, fetch_book_fn=None, load_token_index_fn=None, clock_fn=None) -> dict`
- Produces files: `detected.jsonl`, `raw_transactions.jsonl`, `books.jsonl`, `receipts.jsonl`, `signals.jsonl`, `mined_target_fills.jsonl`, `SUMMARY.json`, `SOURCE_AUDIT.json`, `token_map_used.json`.

- [ ] **Step 1: Write a failing async test with a scripted fake WebSocket and injected RPC/book functions. Assert durable raw-tx first writes, event dedupe, pre-book fetch, receipt resolution, post-book fetch, and coverage reconciliation.**
- [ ] **Step 2: Add a failing test that a repeated transaction after reconnect keeps the first `first_seen_ts`.**
- [ ] **Step 3: Implement the async subscription, receipt resolver, artifact writer, and existing Stage AE summary/coverage helpers.**
- [ ] **Step 4: Run the focused tests and require all tests to pass.**

### Task 3: Independent same-denominator comparison

**Files:**
- Create: `scripts/compare_pending_channels.py`
- Create: `scripts/test_compare_pending_channels.py`

**Interfaces:**
- Produces: `common_denominator(http_result, ws_result) -> dict`
- Produces: `compare_results(http_dir, ws_dir, output=None) -> dict`

- [ ] **Step 1: Write failing tests** for exact denominator matching, common block filtering, channel-only sets, role counts, paired first-seen timing, and denominator mismatch failure.
- [ ] **Step 2: Run the focused tests and confirm the expected failures.**
- [ ] **Step 3: Implement comparison using only independently recomputed mined keys and saved signal events.**
- [ ] **Step 4: Run the focused tests and require all tests to pass.**

### Task 4: Pre-live smoke and protocol conformance

**Files:**
- Create: `/private/tmp/stage-af-smoke-<random>/`

- [ ] **Step 1: Run a short direct WebSocket smoke with injected or short live time and require full tx objects, at least one subscribed stream, and no order submission.**
- [ ] **Step 2: Verify the smoke artifact has raw transcript, event, book, receipt, mined-scan, summary, and source-audit fields compatible with the Stage AE audit.**
- [ ] **Step 3: Record transport availability and do not start the 60-minute sample if full transactions are unavailable.**

### Task 5: Concurrent 60-minute live comparison

**Files:**
- Create: `data/research/target_behavior_replication_2026-11-04/stage_af_ws_pending_order_observability_<UTCstamp>/`
- Create: `data/research/target_behavior_replication_2026-11-04/stage_af_http_control_<UTCstamp>/`

- [ ] **Step 1: Start the WebSocket probe and unchanged HTTP Stage AE probe within the same minute for 60 minutes.**
- [ ] **Step 2: While running, verify collector PIDs and tape freshness at least once; do not restart collectors.**
- [ ] **Step 3: Run the existing Stage AE independent audit on both result directories and require `ok: true`.**
- [ ] **Step 4: Run the comparison and independently recheck the common-block denominator set equality.**
- [ ] **Step 5: Write `STAGE_AF_RESULT.md` with coverage, timing, copyability, and the protocol decision boundary.**

### Task 6: Layered verification and archive

**Files:**
- Modify: target package README and archive summary
- Modify: top-level README current-state block
- Modify: global research manifest and sidecar

- [ ] **Step 1: Run focused Stage AF tests, both channel audits, comparison audit, and full pytest regression.**
- [ ] **Step 2: Run `compileall`, `git diff --check`, `verdict_preflight.py`, artifact SHA manifest verification, and regenerable-cache cleanup.**
- [ ] **Step 3: Rebuild the global research manifest and verify all hashes.**
