# Handoff — collector integrity

- Mission: `collector_data_integrity_20261120T203321Z`
- Status: **RUNNING / DATA_INCOMPLETE**, Production **NO-GO**.
- Code: commit `5328430` (`collector: stabilize full-universe L2 sessions`).
- Live family: parent `53976`, recorder `53978`, sweeper `53979`, L2 `53980`.
- Verified public session: `03ca0550de71484d9ab5933f5ae6622a`
  - 868/868 ready, 9 pair-preserving shards, 0 gaps, 0 reconnects, 0 errors
  - natural stop boundary, `session_complete=true`, replay `coverage_complete=true`
  - 868 tokens seen/ready, 0 replay gaps, 0 replay anomalies
  - tape retained; evidence in `data/research/cleanroom_20261123T061200Z/`
- Live successor: `3ab0ec8c6bfe4aebab45bd22d7b5c732` (not yet evidence).
- Current scope: `highest-temperature` only, `vol24 >= 500`, both YES and NO;
  all 434 active conditions / 868 tokens; minimum `vol24` 500.028.
- Cleanup: 5.68 GB failed tapes + 8.47 GB superseded tapes deleted after hashes;
  disk 13 GiB used / 326 GiB free; swap flat at 968.94 MB.
- Remaining blockers: server-book provenance 21,380/39,663, 1,660 top
  mismatches; no authenticated own-order lifecycle evidence. Do not claim
  queue/fill/maker-taker/fee perfection from public L2 alone.
- Exact next action: retain the verified tape, verify the successor at its
  natural stop, then resolve provenance and private lifecycle evidence without
  lowering the 95% gate.
