# P2 v3 target-like paper preregistration

- Preregistered: `2026-10-30T14:24:23Z`
- Arm: `shadow_target_like_q8090_low5070_v3`
- Planned study start: `2026-10-30T14:35:00Z`
- Fixed deadline: `2026-11-29T14:35:00Z`
- Status: `PREREGISTERED_NOT_STARTED`
- Scope: research-only, cash-only, no leverage, **no parameter sweep**
- Production: unchanged **NO-GO**

v3 supersedes v2 before any formal-study fills. v2 is preserved because its
evaluator could still read post-cutoff state for risk/coverage and used market
print time where the ledger cutoff must use booking time. v3 changes only the
evaluator correctness; the strategy parameters are unchanged.

## Corrected mechanism statement

- NO 0.50-0.70 is the **cheap-pair lock** sleeve: historical total
  +$2,384.6, pair lock +$2,271.7, residual +$113.0.
- NO 0.80-0.90 is the **residual/carry** sleeve: historical total
  +$4,458.5, pair lock +$148.7, residual +$4,309.7.
- Fresh YES initiation is disabled. Held-NO YES completion is allowed only
  when the pair remains <= $1.
- Historical attribution is not a forward PASS. The 30-day window must prove
  both survival and mechanism attribution.

## Frozen limits

- $500 total, $20 per city-date event, $100 per city.
- **$100 peak unmatched-leg cost**, enforced while quotes rest and while fills
  are booked.
- 200 conditions, 5-share minimum-size quotes, 2x FIFO, 30-second cycle.
- No weather value veto.
- No changes to existing b250/lowonly/cap1000 production-paper arms.

## Frozen evaluator

The gate binds `gate_sha256`, the exact state-config fingerprint, the fixed
since/deadline, heartbeat continuity with <=300-second gaps, booking-time
event cutoff, cutoff-replayed positions/coverage/risk, markout sample coverage
>=80%, and one-shot terminal markers.

Exact argv, hashes and thresholds: `P2_PREREG.json`.
