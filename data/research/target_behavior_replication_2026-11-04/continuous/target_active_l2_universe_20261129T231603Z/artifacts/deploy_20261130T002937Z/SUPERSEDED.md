# SUPERSEDED — session 5e5fbac37fd847b0971f0e54c1181a02

Status: **INVALID / DO NOT ADMIT**.

Deployed before the `d52987c` live-cache fix, so every metadata-free full-book
refresh reset `tick_size` from the token's real grid to `0.01` in the live
cache. In the first 13 minutes the tape already contained 612 refresh books
with absent tick metadata (many tokens use a `0.001` grid), and the same
refresh/delta race remained able to poison `server_time_regressions` /
`stale_changes` and trigger the watchdog.

- Start: `2026-11-30T00:29:37Z` (boundary epoch `1795998577.1658728`)
- Manifest SHA-256: `5e03bbe2812c4687682a12bacd07ab555e2358ab5ff407ccfafd0c5e8e15057f`
- Registered tokens: 2,068; 7 shards; fees complete at supersede time.
- It was stopped deliberately for the deployment-breaking cache defect and
  did not reach a natural 24-hour stop. It must never be admitted.

Superseded by the session started after commit `d52987c`.

## Recorded stop

- Stop boundary epoch: `1795999440.838437` (`2026-11-30T00:44:00Z`)
- Duration: `863.67s` (far below the required `86,400s` natural window)
- Boundary flags: `session_complete=true`, `session_clean=true` only in the
  coverage sense; the session was force-stopped and is not a natural 24-hour
  confirmation session.
- It therefore fails the natural-duration admission gate and remains
  **INADMISSIBLE** despite the boundary flags.
