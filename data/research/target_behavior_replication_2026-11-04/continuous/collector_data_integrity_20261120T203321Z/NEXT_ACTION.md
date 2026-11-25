# Next action

1. Await `REPLAY.json` and require complete/clean exact-session replay with
   zero gaps, invalid events, crossed books, unresolved tokens and unexpected
   anomalies; reconciled snapshot counts must reproduce exactly.
2. Await `DEPTH.jsonl` plus summary. Require no missing depth in scope, zero
   top mismatches, exact session/manifest identity, valid both-leg clocks/hashes/
   locators, and no crossed books or out-of-session nonempty rows.
3. Run the frozen pair strategy over the verified depth tape and retain its
   fill log.
4. Apply the per-fill depth and fee evidence gate to every retained fill.
5. If all gates pass, write the final admission result and update the research
   status. If any gate fails, preserve the failure and do not admit the session.
6. Authenticated own-order lifecycle remains **DATA_BLOCKED**; PnL remains
   **PNL_PENDING**; production remains **NO-GO**.
