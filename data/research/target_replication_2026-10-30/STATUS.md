# Target replication P0-P4 status

Updated: `2026-10-31T15:06Z`

| phase | implementation | current evidence | status |
|---|---|---|---|
| P0 same-time target ledger | fail-closed concurrent snapshot + v5 receipts + offline audit | narrow capture path reviewed; real closed/open/activity snapshot still lacks atomic cutoff, >10k open proof, and cash reconciliation | **NARROW CAPTURE-COMPLETE / FULL LEDGER PARTIAL OPEN** |
| P1 split mechanisms | cheap-pair merge vs low-price NO carry | 65 deduplicated windows, historical total **+$18,814.9 / +0.99c**; forward acceptance is now delegated to v4 | **HISTORICAL ATTRIBUTION COMPLETE; FORWARD OPEN** |
| P2 target-like paper arm | one frozen arm, no sweep; 24h/72h pilot checkpoint | v4 preregistered and started from an empty state at **2026-10-31T15:00:00Z**; deadline **2026-11-30T15:00:00Z** | **ACTIVE / RESEARCH-ONLY; 72h CHECKPOINT SCHEDULED** |
| P3 30-day research gate | cutoff-only gate + markout provenance + one-shot markers | **WAIT (0.0/30d)**; continuity true; no terminal marker; early pilot report due **2026-11-01T15:05:00Z** and 72h report due **2026-11-03T15:10:00Z** | **ACTIVE CLOCK / NOT YET ELIGIBLE** |
| P4 pre-live evidence | strict read-only evidence audit | credentials/state/ledger/account-confirmed fills absent | **BLOCKED / NOT READY** |

## v4 launch record

- Prereg: `P2_PREREG.json`, SHA-256
  `0ccdc28f377db5d615b3b52b275141a9073b8484fc2306ade47ab93c2b2aed65`.
- Start record: `P2_START_V4.json`, SHA-256
  `d6a88a393cd80b6baf51552d41445e9827431dbb5e49483ec9c725c0753e9cd2`.
- Gate: `scripts/target_replication_gate.py`, SHA-256
  `03376d3b8de053aaef68221d991b29734f2103702c00c8438d0aa2ef066a289e`.
- Formal state started at `2026-10-31T15:00:00.887181Z`; initial positions were
  empty, config hash matched, and no live order path was enabled.
- Current runtime snapshot: `P2_RUNTIME_STATUS_V4.json`.
- Current non-terminal gate status: `P3_GATE_WAIT_V4.json` and
  `P3_GATE_WAIT_V4.log`.
- Early pilot policy: `P2_PILOT_V4_72H.json` and
  `P2_PILOT_V4_72H.md`; independent launchd runner
  `scripts/target_v4_checkpoint.py`.

An accidental launchd restart started v4 at **22:53:40 CST**, before the
preregistered start, after the old watchdog was stopped. It produced **0
fills, 0 positions, and a 0-byte event ledger**. It was stopped before the
formal window. Its complete state, heartbeat, quote audit, forward heartbeat,
empty ledger, log, and manifest are preserved under
`P2_EARLY_START_V4_20261031T145415Z/` as **EXCLUDED_PRE_START_PROCESS** and
must never enter gate evaluation.

## Terminal runbook

1. At the deadline, stop/freeze the arm before any post-deadline booking can
   enter its ledger; keep the tape recorder and sweeper alive for markout
   observations.
2. Wait until at least **2026-11-30T16:10:00Z** (`deadline + 1h + 10m` slack)
   before generating the final markout.
3. Generate the markout and run the terminal gate exactly once with the frozen
   prereg/code/config bindings.
4. A terminal PASS or FAIL is written as a one-shot marker. A WAIT report is
   not terminal evidence and must not be represented as one.

## Boundaries

- Do not alter the three pre-existing production paper profiles or their gates.
- Do not optimize the target arm by changing bands/sizes before the frozen 30 days.
- Do not treat a target research PASS as production authorization.
- Do not go live without explicit funding authorization and account-confirmed
  fill/order/partial/reject/fee/queue evidence.
- Current production decision: **NO-GO**.

See `P3_GATE_STATUS.md`, `P1_SUMMARY.md`, `P0_CAPTURE_STATUS.md`, and
`P4_LIVE_EVIDENCE.md`.
