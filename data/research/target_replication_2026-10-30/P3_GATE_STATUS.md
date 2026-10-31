# P3 target-replication gate status

Updated: `2026-10-31T15:06Z`

- Active target-like 30-day window: **v4**
- Study start: **2026-10-31T15:00:00Z**
- Fixed deadline: **2026-11-30T15:00:00Z**
- Current verdict: **WAIT (0.0/30d)**
- Current continuity: **true** at first status collection
- Current terminal marker: **NONE**
- Current fills / positions: **0 / 0**
- Production status: unchanged **NO-GO**

## 24h / 72h pilot checkpoint

The formal 30-day gate is unchanged. An independent pilot checkpoint is
scheduled to produce an early readout:

- 24h early report: **2026-11-01T15:05:00Z**
- 72h report: **2026-11-03T15:10:00Z** (72h + 10m markout grace)
- policy: `P2_PILOT_V4_72H.json`
- runner: `scripts/target_v4_checkpoint.py`

At 72h the runner briefly freezes v4, generates a markout, applies the
predeclared early thresholds, then resumes v4 unless the verdict is
`HARD_STOP`. A hard stop leaves v4 paused and preserved; it never creates a
production authorization or a formal 30-day PASS.

## Version history

| version | status | reason |
|---|---|---|
| v1 | superseded | produced one paper fill before the gate hash was frozen |
| v2 | superseded | zero formal-study fills; gate could read post-cutoff risk/coverage and replay print time instead of booking time |
| v3 | superseded before start | independent review found remaining false-PASS/markout/heartbeat/hard-limit defects; no formal v3 state or clock exists |
| v4 pre-start process | **excluded evidence** | LaunchAgent KeepAlive restarted the new watchdog before `since`; it produced 0 fills / 0 positions, was stopped, and is archived under `P2_EARLY_START_V4_20261031T145415Z/` |
| v4 formal | **ACTIVE** | fresh state started at `since`; prereg, start, config, code, heartbeat, quote audit and runtime snapshot are recorded |

v1/v2/v3 preregistrations, dry runs, runtime snapshots and superseded records are
preserved in `data/research/target_replication_2026-10-30/`.

## Frozen gate contract

The gate evaluates from a cutoff booking-time ledger only. It binds:

- gate, `carry_gate`, `pmlib`, markout-source and research-arm code hashes;
- exact argv and state-config hash;
- fixed since/deadline and heartbeat source;
- cap, settle lag, max gap, markout horizons/slack/coverage;
- hard limits: exposure, pair cost, fresh-YES prohibition, quotes, residual;
- event-carried slug/end metadata;
- strict event/ledger parsing and settlement cost basis;
- state positions, cash and realized reconciliation to ledger replay;
- markout provenance including immutable book-tape hash and observation cap;
- malformed tombstone rejection and zero-sample numeric sentinels;
- one-shot terminal markers.

`pair_completion` is the target-comparison condition-level metric, not a
share-level completion ratio. `maxdd` is realized-cash drawdown from
merge/flatten/settle events; it is not a wallet-mark-to-market drawdown.

## Current evidence

- `P2_PREREG.json` and `P2_START_V4.json` are before `since` and byte-bound.
- `P2_RUNTIME_STATUS_V4.json` records the formal runtime state and PIDs.
- `P3_GATE_WAIT_V4.json` is a **non-terminal status artifact**; it is not a
  terminal report or marker.
- The formal state was absent immediately before `since`; the pre-start
  process is preserved separately and is excluded from all gate calculations.

## Terminal command policy

At the deadline, freeze/stop the arm so no post-deadline event enters its
ledger. Keep tape recording alive, wait until at least
**2026-11-30T16:10:00Z** for the final 1h markout plus 10m slack, generate the
markout, then run the terminal evaluator once with the frozen prereg and code
hashes. Do not emit a terminal marker from a WAIT or partial horizon.

Even a future target-replication PASS is research-only and does not override
the production 3.83c/120h/30d gates or authorize live money.
