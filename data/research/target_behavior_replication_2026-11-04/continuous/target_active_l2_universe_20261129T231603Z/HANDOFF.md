# Handoff — ready to deploy repaired final PIT session

- Status: **READY_TO_DEPLOY — no live confirmation session**
- Prereg: `PREREG_20261202T155246Z_FINAL.json`
- Prereg SHA-256: `ef23c0d67cab6053b9f085ccaaa0c4aadd7b5c6d27e44c7735b5f4c27ad9a8db`
- Source hashes: `SOURCE_HASHES_20261202T155246Z_FINAL.json`
- Source hashes SHA-256: `03a328db1e406507593d1549a275d99386d0ea907c277f4487826995552a76e5` (38 files, zero mismatches)
- Snapshot: `snapshot_20261202T154800Z_fix`
- Universe: 1,738 conditions / 3,476 tokens / 11 shards
- Target-active conditions: 737; catalog reserve: 1,001
- Snapshot seen time: `1796226623.437079`
- Code/test commit: `be65f7401f693e6f73441585a8891e54726d741b`
- Post-fix preflight: `e86d9dd2ed9648e39e30d6da7939b16f` (`305.153863s`, clean)
- Last invalid session: `71649284e9f64b5d91f7c4802e3055ae` (`1,779.226330s`, permanent stale counters)
- Root cause/fix: `artifacts/ROOT_CAUSE_REPLACEMENT_BOOTSTRAP_RACE_20261202T153105Z.json`; `cf197258a7092af27688fe96a5c22508e0f43dac`

Next: launch one fresh 86,400-second deployment from this prereg under
`caffeinate`, start a detached read-only monitor, and keep the session alive to
its natural stop. At stop require complete/clean/full-ready/complete-fee/zero-gap
and zero-stale admission before the unchanged target-taker protocol.

Boundary: PnL `PNL_PENDING`; private lifecycle/queue/fees `DATA_BLOCKED`;
production `NO-GO`. No credentials read; no orders signed or submitted.
