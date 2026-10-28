# Pre-tickfix artifacts (invalid for final evidence)

The following directories were produced before the universe-tick fix in
`shadow.make_quotes` and have been moved to
`data/research/_quarantine_2026-10-28/pre_tickfix_merge_first/`:

- `diag/`
- `clean6/`
- `oos/`
- `bands/`
- `mid/`
- `mid_clean6/`
- `audit_e3c.json` / `audit_e3c.log`

They are retained for debugging only.  The b21 audit found off-grid maker
orders (`0.036` on a `0.01` market), so their fills/P&L must not be used as
final evidence.  Use `postfix/`, `postfix_ladder/`, `postfix_mid/`, and
`summary.json` instead.
