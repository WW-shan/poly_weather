# Handoff — live repaired final PIT confirmation session

- Status: **RUNNING — effect not yet achieved**
- Session: `1770b2dfcafa412388ae7381f89a6425`
- Start: `2026-12-02T15:57:58.651204Z`
- Expected natural stop: `2026-12-03T15:57:58.651204Z`
- Prereg: `PREREG_20261202T155246Z_FINAL.json`
- Prereg SHA-256: `ef23c0d67cab6053b9f085ccaaa0c4aadd7b5c6d27e44c7735b5f4c27ad9a8db`
- Source hashes SHA-256: `03a328db1e406507593d1549a275d99386d0ea907c277f4487826995552a76e5`
- Snapshot: `snapshot_20261202T154800Z_fix`
- Universe: 1,738 conditions / 3,476 tokens / 11 shards
- Startup: 3,476/3,476 ready, 22 physical lanes, complete fees, zero gaps/reconnects/errors/stale changes
- Startup checkpoint: `artifacts/deploy_20261202T155700Z_fix/STARTUP_CHECKPOINT.json`
- Startup checkpoint SHA-256: `cefafeb95398c33a9e672db92a1af0f607bcd3546c2dd7738742250d5a7b2162`
- Detached monitor PID: `59372`; five-minute checkpoints in the deploy directory
- Detached stop-only autofinish PID: `62966`; state/result files in the deploy directory; script SHA-256 `6529ffd5bbe0d7a16b305bc804dd4d21a7b72d26be9fbfde5ba3e3278c578da3`
- Deploy directory: `artifacts/deploy_20261202T155700Z_fix`

Next: keep the supervisor/recorder/monitor alive through the natural stop. Do
not restart or select another session unless authoritative process/status
evidence proves the current one terminal. At natural stop run
`finalize_target_active_session.py` exactly once; only after admission PASS run
the unchanged target-taker protocol exactly once.

Boundary: PnL `PNL_PENDING`; private lifecycle/queue/fees `DATA_BLOCKED`;
production `NO-GO`. No credentials read; no orders signed or submitted.
