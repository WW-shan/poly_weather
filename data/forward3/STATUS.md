# forward3 status (official start 2026-10-23T12:30:00Z)

Six carry arms are judged independently from the clean restart at
**2026-10-23T12:30:00Z**.  The 120h gate is due **2026-10-28T12:30:00Z** and
the 30-day gate **2026-11-22T12:30:00Z**.  Use `scripts/forward3_gate.py`; the
legacy `scripts/forward_gate.py` reads a different hard-coded candidate list
and is not a forward3 verdict.

The early 13.4h read is in
`gate/checkpoint_2026-10-24T0155Z.txt`: realized is positive for all six arms
but `eq_mkt` is negative because open inventory is marked at mid, so no arm is
remotely at the 120h gate.  All arms were restarted on the quote-boundary fix
at about 09:49 CST; the official `since_utc` did not move and the interruption
was under one minute.  Ledger audit after restart: 0 real mismatches, 0 stale
replays, 0 duplicate fill groups for all six arms.

No marks are substituted for settlement.  `h8l3f50_8095` had a 25-share
boundary duplicate repaired before this checkpoint; see FINDINGS §336.
