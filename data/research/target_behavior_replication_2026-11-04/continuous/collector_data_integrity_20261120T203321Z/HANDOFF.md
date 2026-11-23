# Handoff — collector integrity

- Mission: `collector_data_integrity_20261120T203321Z`
- Status: **RUNNING / DATA_INCOMPLETE**, Production **NO-GO**.
- Code: commits `5328430` and `e51d9dd` on `main`.
- Verified sessions (natural stop + replay `coverage_complete=true`):
  - `03ca0550de71484d9ab5933f5ae6622a`: 434 conditions / 868 tokens; payload removed after verification.
  - `3ab0ec8c6bfe4aebab45bd22d7b5c732`: 434 conditions / 868 tokens; payload retained.
- Failed 896-token session: `fd521767e7914b10927c97081d2b3145`,
  448 conditions, 1 real disconnect, `session_complete=false`; payload removed
  after hash/stop evidence was frozen.
- Live session: `78ea1b8914804dab9dcc2f52f6a9613d`, 447 conditions / 894 tokens,
  currently 0 gaps, 0 reconnects. Not yet evidence.
- Cleanup: failed tapes plus superseded verified tapes removed after hashes;
  disk is 13 GiB used / 325 GiB free; swap is flat at 968.94 MB.
- Remaining blockers: server-book provenance 21,380/39,663 (1,660 top
  mismatches); authenticated own-order lifecycle evidence unavailable.
- Do not claim “perfect” or “fully backtest-ready” until both blockers are
  resolved. Public L2 is sufficient for public placement/fill simulation only.
