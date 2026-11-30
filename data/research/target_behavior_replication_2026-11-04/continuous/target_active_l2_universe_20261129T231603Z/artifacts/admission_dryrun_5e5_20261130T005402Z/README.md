# Admission pipeline dry run on session 5e5

Purpose: validate the mission finalizer against a closed tape before the real
24-hour candidate stops.

Result: **FAIL on natural duration only**.

- Session: `5e5fbac37fd847b0971f0e54c1181a02`
- Duration: `863.67s` (required `>=86,400s`)
- Replay gate: **PASS 21/21**
- Session boundary + fee gate: **PASS 11/11**
- Trade coverage gate: **PASS 27/27**
- Final admission: `REJECTED` due to `natural_24h_duration=false`

This dry run is not an admitted session and must never be used as a backtest
input. It only proves the admission code path executes every gate.
