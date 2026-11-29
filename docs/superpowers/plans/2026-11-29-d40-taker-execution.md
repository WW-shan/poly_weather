# D40 Target-Taker Execution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Run one fail-closed, read-only public-data execution experiment on the admitted `d40` L2 session using the already frozen target-taker branch.

**Architecture:** Freeze the protocol before data acquisition; fetch only the target's public activity for the natural d40 window; decode public OrderFilled order lifecycles; select orders with the unchanged Stage-T/Phase-2 rule; replay the d40 L2 state at the 30-second decision point; independently audit the execution gate. No settlement, PnL, private lifecycle, queue, or live order is used.

**Tech Stack:** Python 3.11, existing `target_order_lifecycle_audit.py`, existing public L2 replay code, JSONL artifacts, SHA-256 manifests.

**Spec:** `data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase2_taker_execution_20261125T042841Z/PROTOCOL.md`

## Global Constraints

- Read-only research; no credentials, order signing, submission, or live trading.
- Use only public activity/API, public Polygon CTFExchange `OrderFilled` logs, and the admitted d40 tape.
- Signal filter is frozen: target-owned taker order, BUY YES, VWAP < 0.30, no prior target maker in the same condition within 1h.
- Primary decision delay is 30 seconds. 5/15/60 seconds are diagnostic only and must not select a different branch.
- L2 state must be ready, full-depth, non-synthetic, and causal by both received and server timestamps.
- Fees are public point-in-time schedule; stress 0 and 0.01 per share.
- Settlement, PnL, private queue, partial maker fills, cancel/replace, and private fee receipts remain out of scope.
- Existing thresholds must not be relaxed after observing results.

## Review Focus

- The fetched activity window must exactly match the d40 natural window and have a complete cursor receipt.
- A target-as-taker fill against another maker must never be treated as a target-owned order.
- A prior maker in the same condition within one hour must suppress the signal.
- Every execution request must use a causal d40 book state; no future or synthetic depth.
- A result below 100 fills must remain `DATA_INCOMPLETE_SAMPLE`, not become a profitability verdict.

### Task 1: Freeze the experiment inputs and protocol

**Files:**
- Create: `data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/d40_taker_execution_20261129T131700Z/PREREG.json`
- Create: `.../PROTOCOL.md`
- Create: `.../RUN_STATUS.json`

**Interfaces:**
- Consumes: `d40` admission evidence and the prior Phase 2 protocol.
- Produces: immutable preregistration with input paths and hashes before target activity is fetched.

- [x] Write the prereg with the exact d40 window, signal rule, execution semantics, gates, and prohibitions.
- [x] Hash the prereg and protocol.
- [x] Record `RUN_STATUS.json` as `PREREGISTERED`.

### Task 2: Acquire exact-window public target activity

**Files:**
- Create: `.../TARGET_ACTIVITY_D40.jsonl`
- Create: `.../TARGET_ACTIVITY_RECEIPT.json`
- Create: `.../ACTIVITY_COMMAND.txt`

**Interfaces:**
- Consumes: target wallet `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d` and the d40 start/stop timestamps.
- Produces: cursor-complete public activity rows and receipt.

- [x] Fetch the exact window with the opaque-cursor collector.
- [x] Verify the receipt is complete and every row belongs to the requested wallet and window.
- [x] Record the activity SHA-256 and row count.

### Task 3: Decode public target-owned order lifecycle

**Files:**
- Create: `.../chain_lifecycle/result.json`
- Create: `.../chain_lifecycle/fills.jsonl`
- Create: `.../chain_lifecycle/orders.jsonl`
- Create: `.../CHAIN_COMMAND.txt`

**Interfaces:**
- Consumes: exact-window activity, public Polygon RPC, CTFExchange OrderFilled logs.
- Produces: target-owned order rows with role, side, token, timestamps, total shares, VWAP, and fill counts.

- [x] Run the existing lifecycle audit with the exact activity input and date window.
- [x] Verify zero unmapped fills and no token/condition conflicts.
- [x] Record whether target-owned taker orders are present; a zero count stops the run as `DATA_BLOCKED`.

### Task 4: Freeze signal selection and audit the branch population

**Files:**
- Create: `.../SELECT_SIGNALS.py`
- Create: `.../SIGNALS.jsonl`
- Create: `.../SIGNAL_SELECTION.json`

**Interfaces:**
- Consumes: `chain_lifecycle/orders.jsonl` and activity token-to-leg mapping.
- Produces: deterministic primary signal rows and an explicit rejection count.

- [x] Implement the unchanged Phase-2 selector against the d40 inputs.
- [x] Add a focused test for the exact filter and prior-maker suppression.
- [x] Run the selector and verify no parameter was changed.
- [x] If signal count is zero, stop as `DATA_INCOMPLETE_SAMPLE`.

### Task 5: Replay causal d40 depth and evaluate the execution gate

**Files:**
- Create: `.../REPLAY_L2.py`
- Create: `.../EXECUTION_RESULTS.jsonl`
- Create: `.../EXECUTION_SUMMARY.json`
- Create: `.../EXECUTION_GATE.json`
- Create: `.../audit/PHASE5_INDEPENDENT_AUDIT.json`

**Interfaces:**
- Consumes: signal rows, d40 L2 tape, d40 manifest/universe, public fee schedules.
- Produces: decision-time book coverage, fills, caps, fees, and a gate verdict.

- [x] Add a focused test for causal book selection and shared-depth cap.
- [x] Replay the primary 30-second decision and diagnostic delays on d40.
- [x] Verify every fill is causal, within limit, and depth-capped.
- [x] Run an independent audit of counts, timestamps, arithmetic, and boundaries.
- [x] Emit `DATA_INCOMPLETE_SAMPLE` if fills < 100; otherwise emit the frozen execution gate result.

### Task 6: Preserve evidence and version-control the run

**Files:**
- Create: `.../README.md`
- Create: `.../SHA256SUMS`
- Modify: `.../FINDINGS.md`
- Modify: `.../LEDGER.jsonl`

- [x] Write the result summary and exact next action.
- [x] Hash all result artifacts.
- [x] Commit only these explicit paths and push `main`.
