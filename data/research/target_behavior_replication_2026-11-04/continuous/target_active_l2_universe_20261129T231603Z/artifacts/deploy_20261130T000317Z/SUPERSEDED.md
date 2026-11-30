# Superseded deployment

Session `35a0aa8bc1484256a3a234f8043c7c06` started cleanly but the then-running
supervisor treated non-mutating `superseded_deltas` as a fatal integrity
condition. The supervisor terminated the L2 child at `2026-11-30T00:08Z`
without a stop boundary. This deployment is not an admitted session and cannot
be used. The watchdog distinction is fixed and covered by
`test_l2_worker_watchdog_allows_superseded_updates_without_repair`.
