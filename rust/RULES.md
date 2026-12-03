# Implementation rules

- Public read-only data only. Never add credential, signing, private API, or
  order-submission paths.
- Missing fee/tick/min-size/lifecycle evidence is unknown, not zero or healthy.
- Never use a future catalog epoch or future observation to admit an earlier
  event.
- Never carry a book across a gap, reconnect, generation change, or sequence
  discontinuity.
- Full aggregated depth is retained; no execution decision may use only touch.
- Every simulated fill must say `own_fill_exact=false` unless private evidence
  is separately supplied and verified. This app does not supply it.
- `PNL_PENDING` and `NO-GO` remain in reports until separate gates pass.
- Runtime data and raw tapes stay out of git; only compact reports and tests
  are committed.
- Use explicit `git add` paths; never `git add -A`, `git add .`, `git commit -a`,
  or `git clean -fd`.
