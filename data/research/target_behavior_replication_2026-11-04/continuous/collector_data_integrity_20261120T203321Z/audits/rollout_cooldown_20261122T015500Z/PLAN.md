# Rollout plan — cooldown fix

Target launchd label: `com.polyweather.research-collector`.

Preconditions:
- current L2 session stops naturally (stop boundary present);
- no duplicate collector parent/children;
- current `l2_status.json` is healthy with 0 errors/drops.

Steps:
1. Capture pre-restart processes, launchctl state and L2 status.
2. kickstart only after the current session stop boundary is observed.
3. Verify one parent and one recorder/sweeper/L2 child family; no old PIDs.
4. Require fresh session, registered==ready, missing=0, errors=[], buffer_pending=0, drops=0.
5. Run 60 samples over >=5 minutes; record RSS, swap, PID stability and status age.
6. Preserve the evidence; do not claim reconnect behavior until a real reconnect is observed.
