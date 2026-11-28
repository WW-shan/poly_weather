# Research Status — 2026-11-28

## Current data verdict

**PUBLIC_L2_BACKTEST_DATA_ADMITTED** for natural session
`06cf6618a481476185feba87add2d1e2`. This is a read-only public-data
sufficiency verdict, not a profitability or production verdict.

| Layer | Status |
|---|---|
| New natural public L2 session | PASS — complete + clean |
| Token readiness / fee schedules | PASS — 596/596; complete |
| Manifest-bound replay | PASS — 21/21 checks |
| Frozen trade coverage | PASS — zero missing/pending/duplicate/invalid/unclassified |
| Session boundary / fee gate | PASS |
| Current 7-shard collector window | PASS_WINDOW_ONLY — 91/91 samples |
| Authenticated own-order lifecycle / queue / private fees | DATA_BLOCKED |
| PnL | PNL_PENDING |
| Production | NO-GO |

Evidence:
`data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/public_l2_admission_06cf_20261128T005500Z/FINAL_ADMISSION_06CF.json`.

## Reset/restart storm diagnosis

Of 68 completed sessions after the preceding clean boundary, 61 recorded
`no close frame received or sent` transport errors across 5–11 shard layouts.
The median burst contained 7 errors across 6 shards within 0.122 seconds. This
supports an external WebSocket transport termination mechanism; shard count
alone is not confirmed as the cause. The watchdog is functioning as an integrity
guard by retiring permanently polluted sessions, but it does not repair the
external transport.

The current 7-shard/666-token session `fe9eee954d5348ccbc82575d478ae53f`
passed a fixed 15-minute, 91-sample observation with zero bad samples, no
session change, and fresh heartbeat/sources/trade-feed. It remains a window
result until its natural three-hour stop and replay/coverage audit.

Diagnosis evidence:
`.../audits/l2_shard_scale_repair_20261128T002100Z/RESET_STORM_DIAGNOSIS.json`.

## Boundaries

Authenticated own-order lifecycle, exact own queue, partial maker fills,
cancel/replace and private fee receipts remain **DATA_BLOCKED**. PnL remains
**PNL_PENDING** and production remains **NO-GO**. No credential was read and no
order was signed or submitted.
