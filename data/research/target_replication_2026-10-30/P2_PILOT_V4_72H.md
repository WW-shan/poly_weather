# v4 24h / 72h pilot checkpoint

This is an **early research checkpoint**, not a replacement for the frozen
30-day target-replication gate.

- Policy: `P2_PILOT_V4_72H.json`
- 24h early report: `P2_PILOT_V4_24H_REPORT.json`
- 72h report: `P2_PILOT_V4_72H_REPORT.json`
- 72h markout: `P2_PILOT_V4_72H_MARKOUT.json`
- Scheduler: `scripts/com.polyweather.target-v4-checkpoint.plist`
- Runner: `scripts/target_v4_checkpoint.py`

## Schedule

- Early report: **2026-11-01T15:05:00Z**
- 72h report: **2026-11-03T15:10:00Z** (72h + 10m markout grace)

The scheduler runs every five minutes. At the 72h report it briefly freezes
v4 with `SIGSTOP`, generates the markout, evaluates the pilot thresholds, and
then either resumes v4 or leaves it paused on a hard stop. The formal 30-day
preregistration and its code/config hashes are unchanged.

## Decision rule

- `HARD_STOP`: any hard-limit violation; continuity failure; fewer than 20
  fills or 5 realized events; realized below -$25; realized drawdown above
  $125; 10m markout coverage below 50%; 10m median below -1c; 1h median below
  -2c.
- `CONTINUE`: at least 50 fills, 10 realized events, positive realized, at
  least 50% condition-level pair completion, at least 15% merge/buy shares,
  at least 2 positive realized days, 10m markout coverage at least 80%, 10m
  median at least 0, 1h median at least -0.5c, and realized drawdown at most
  $75.
- `WATCH`: no hard-stop condition, but not enough evidence for `CONTINUE`.
  v4 resumes and remains research-only.

A 24h `RED_FLAG` is an early warning only; it does not stop the arm. A 72h
`HARD_STOP` leaves v4 paused for inspection rather than spending the rest of
the 30-day window. No checkpoint verdict authorizes live money.
