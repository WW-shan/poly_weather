# P4 pre-live evidence audit

- Audited: `2026-10-31T09:20Z`
- **Status: BLOCKED / NOT READY**
- Live orders submitted: **0**
- Production decision: **NO-GO**

## Credential presence only

No secret value was read into the report or printed.

| item | status |
|---|---|
| `PRIVATE_KEY` / `POLYMARKET_PRIVATE_KEY` | absent |
| `POLY_FUNDER` / `POLYMARKET_DEPOSIT_WALLET` | absent |
| `POLY_ALLOW_LIVE` / `ALLOW_LIVE` unlock | absent |

Even if credentials were present, this audit would not authorize trading.

## Local account evidence

The canonical live files are absent:

- `data/live_combined_state.json`: missing
- `data/live_combined_state_ledger.jsonl`: missing
- `data/live_combined_state.json.lock`: stale 5-byte lock, not evidence

Consequently:

- account-confirmed fills: **0**
- exchange order IDs: **0**
- partial-fill evidence: **0**
- reject/failure evidence: **0**
- fee/rebate observations: **0**
- cancel/replace observations: **0**
- ledger wallet/profile identity: **missing**
- queue-position observations: **0**
- small live smoke: **absent**

The earlier `live_fill_calibration_2026-10-25.json` is **not** live-money
evidence. It measures paper shadow fill counts against historical prints to
calibrate a queue multiplier and explicitly has no settlement verdict.

## Gate state

The 120h canonical gate was hardened and independently re-reviewed. It now
recomputes from committed booking-time events and fail-closes on missing or
uncommitted ledgers, print-time cutoff leakage, missing inventory, fabricated
cash events, invalid lifecycle ordering, and inconsistent market metadata.

It still has **no passing 120h arm**. `--check-live-gates` exits `2` with:

- `forward_gates_ok=false` — 120h gate has not passed;
- `conclusion_ready=false` — legacy A/B direction is inconsistent;
- `p4_evidence_ok=false` — canonical live state is missing.

Local receipts and client identity are not exchange-signed attestations.
Queue position, actual fee/rebate amount, and cancel/replace have no trusted
producer in the installed SDK path, so those requirements remain hard blocks.

## Required before reconsideration

1. Explicit funding authorization and a separate security review;
2. a separately authorized one-shot protocol smoke (not the disabled strategy probe and not a strategy loop);
3. exchange account-confirmed fill/trade records with order IDs;
4. partial-fill, reject and cancel/replace outcomes;
5. actual fee/rebate accounting (not only `fee_rate_bps`);
6. ledger wallet/profile identity matching the canonical state;
7. independent queue-position/cancel-replace latency evidence;
8. paper-vs-live differences explained within a predeclared tolerance.

This is intentionally fail-closed: no credentials or account evidence means
no strategy live loop. A separately authorized protocol probe must still write
durable exchange/account evidence and must not be treated as a strategy PASS.

## Reproduce

```bash
python3 scripts/live_evidence_audit.py \
  --json data/research/target_replication_2026-10-30/P4_LIVE_EVIDENCE.json
python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates
```

Evidence file: `P4_LIVE_EVIDENCE.json` and `P4_LIVE_EVIDENCE.log`.
