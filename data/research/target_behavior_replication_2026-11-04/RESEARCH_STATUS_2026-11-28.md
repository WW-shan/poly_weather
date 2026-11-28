# Research Status — 2026-11-28

## Current data verdict

**PUBLIC_L2_BACKTEST_DATA_ADMITTED** for the newest natural session
`d40f8e08439548d68320276488001c27` (and previously for `06cf…`).

| Layer | Status |
|---|---|
| New natural public L2 session | PASS — 10,792.9s, complete + clean |
| Token readiness / fee schedules | PASS — 882/882 on 441 conditions, 9 shards |
| Manifest-bound replay | PASS — 21/21 checks |
| Frozen trade coverage | PASS — 27/27 checks; 2,332/2,332 realtime, 893/893 taker expected |
| Session boundary / fee gate | PASS — 11/11 checks |
| Post-admission 15m live health | PASS — 380/380 current tokens, zero errors/gaps/reconnects |
| Authenticated own-order lifecycle / queue / private fees | DATA_BLOCKED |
| PnL | PNL_PENDING |
| Production | NO-GO |

Evidence:
`.../audits/public_l2_admission_d40_20261128T101600Z/FINAL_ADMISSION_D40.json`.

## Transport findings

Failed sessions after the preceding clean boundary showed near-zero application
heartbeats across multiple shards before simultaneous `no close frame received
or sent` closures. The failed direct-path probe was invalid because the host
remained on the macOS system proxy and a true direct handshake timed out. The
later natural 9-shard session maintained a healthy 10-second PING cadence and
completed cleanly, rejecting the hypothesis that shard count alone caused the
storm. The remaining boundary is the external proxy/upstream transport path.

## Boundaries

Authenticated own-order lifecycle, exact own queue, partial maker fills,
cancel/replace and private fee receipts remain **DATA_BLOCKED**. PnL remains
**PNL_PENDING**; production remains **NO-GO**. No credential was read and no
order was signed or submitted.
