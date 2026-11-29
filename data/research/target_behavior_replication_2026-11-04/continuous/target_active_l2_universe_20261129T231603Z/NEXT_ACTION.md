# Next Action

1. Complete the final full-suite and compile verification.
2. Freeze `PREREG.json` against the existing snapshot/source hashes.
3. Commit only explicit implementation, tests, docs and mission paths; push.
4. Gracefully restart the local research collector from committed code.
5. Verify exactly one start boundary, complete fees, all shards connected and
   fresh snapshot before leaving it to run.
6. After the natural 24-hour stop, run admission/replay/trade/boundary gates.
7. If admitted, copy and run the unchanged target-taker protocol exactly once.
8. Record DATA_INCOMPLETE if coverage <50% or fills <100. Never relax a gate.
