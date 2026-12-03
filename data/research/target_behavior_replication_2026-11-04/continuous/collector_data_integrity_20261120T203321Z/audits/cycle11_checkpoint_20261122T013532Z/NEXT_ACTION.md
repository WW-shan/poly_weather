# Next action

1. Wait for L2 session `b2992f92ed99455fb4157fda24a6f3ea` to stop naturally; require a complete stop boundary before rollout.
2. `launchctl kickstart -k gui/$(id -u)/com.polyweather.research-collector`, then verify one parent/one collector family, 100% ready, 0 errors/drops, and PID-stable 60-sample soak.
3. Observe a real reconnect; require repair_attempts to stay bounded by generation and repair_generations to advance once.
4. Expand the depth audit to a window with enough eligible conditions; keep top-touch mismatch fail-closed and classify source-time lag vs stale snapshot vs missing token.
5. Re-run the research gate only on a full eligible window; preserve failures. Do not relax 95% provenance, freshness, settlement, fee, or per-fill depth gates.
6. Authenticated own-order/user-channel evidence remains required for exact maker queue, fills, partial fills, cancel/replace and account fees.
