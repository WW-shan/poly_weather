# Public L2 admission — b272

- **Session:** `b2723bf0687547efbc31243b1a042751`
- **Status:** PREREGISTERED while running; outcome not observed.
- **Expected natural stop:** `2026-11-29T14:01:06Z` (`22:01 CST`)
- **Production:** NO-GO
- **Live orders:** 0 signed, 0 submitted

Admit only when all conditions hold:

- `session_complete=true` and `session_clean=true`;
- `928/928` registered, ready and seen;
- complete fee schedule and no missing fees;
- one generation for every shard and zero gaps/reconnects/errors;
- zero invalid/crossed/pending-drop/cap-hit/server-regression/stale/superseded
  events and zero events after stop;
- replay gate PASS;
- trade-coverage gate PASS with zero missing/pending/duplicate/invalid/
  unclassified rows.

The frozen token set is the 928-token, 464-condition intersection of the
manifest's content-addressed token set and universe snapshot. No threshold may
be relaxed after observing the stop.

## Boundary

This is public L2/execution-data admission only. Private own-order lifecycle,
exact queue position, partial maker fills, cancel/replace and private fee
receipts remain `DATA_BLOCKED`; PnL remains `PNL_PENDING`; production remains
`NO-GO`. No credentials or orders.
