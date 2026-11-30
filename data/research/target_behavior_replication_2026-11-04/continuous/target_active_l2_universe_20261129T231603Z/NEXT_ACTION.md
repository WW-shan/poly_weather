# Next Action

1. Leave session `a413acdcf39b487e8cb1199417e872dd` running untouched to its
   natural stop at `2026-12-01T00:44:09Z`; monitor without restarting.
2. After the stop, freeze both boundaries, final manifest, final journal and
   content-addressed snapshot objects into a new admission audit directory.
3. Run the unchanged replay (21/21), trade-coverage (27/27) and fee/session
   boundary (11/11) gates; require duration >=86,400 seconds.
4. If admitted, copy and run the unchanged target-taker protocol exactly once
   with primary delay 30 seconds; diagnostics 5/15/60 are reporting only.
5. Record DATA_INCOMPLETE if coverage <50% or fills <100. Never relax a gate.
