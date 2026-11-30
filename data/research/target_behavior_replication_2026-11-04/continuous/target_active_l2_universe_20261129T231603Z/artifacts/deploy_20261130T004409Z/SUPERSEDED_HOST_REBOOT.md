# SUPERSEDED — session a413acdcf39b487e8cb1199417e872dd

Status: **INVALID / DO NOT ADMIT**.

- Natural start: `2026-11-30T00:44:09.851606Z`
- Host reboot: `2026-11-30T02:54:46Z`
- Forced stop boundary: `2026-11-30T02:54:31.605312Z`
- Duration: `7821.754s` (required >=86,400s)
- `session_complete=false`, `session_clean=false`
- Stop health shows 26 connection closures (`no close frame received or sent`)
  and 26 generation invalidations caused by the host shutdown; this is an
  environment interruption, not an exchange/tape integrity failure.
- Before the reboot the session was clean at 2h with 2,104/2,104 tokens,
  25 connections, complete fees, zero gaps/reconnects/errors/stale/server-time
  counters, and 18 reconciled stale snapshots.

The session is preserved as evidence but must never be admitted or combined
with a later session.
