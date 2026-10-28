# Readiness and parity audit (2026-10-29 Asia/Shanghai)

## Candidate classification

- **Risk-first candidate:** low-only s250, NO 0.80-0.85, 24-48h, 3c
  at-cap pair completion.  It is the only sleeve-isolation arm positive in all
  strict-coverage windows at 2x and 4x FIFO and in b24 OOS.
- **Absolute-P&L candidate:** combined `b250_atcap3c`.  It earns more dollars
  on the good windows, but it is negative in one strict window and has a much
  larger mark-to-market drawdown.
- Neither is approved for real money.

## Direct live answer

`python3 scripts/live_combined.py --profile lowonly_s250_atcap3c --check-live-gates`
at 2026-10-29 00:13 CST:

```json
{
 "frozen_profile_ok": true,
 "forward_gates_ok": false,
 "forward_gates_reason": "120h gate has not passed",
 "paper_config_ok": true,
 "conclusion_ready": true
}
```

The official low-only forward clock is `2026-10-28T16:09:56Z`.  The 120h gate
is due `2026-11-02T16:09:56Z`; the 30-day gate is due
`2026-11-27T16:09:56Z`.  The clock was not backdated: the arm quoted before it
was registered, but those earlier cycles are deliberately excluded.

## Paper/live quote-plan parity

Both candidates were audited against their paper active intervals:

| candidate | expected rows | actual rows | missing | extra | off-grid | undersized | exact |
|---|---:|---:|---:|---:|---:|---:|---|
| low-only (cycle 373) | 7 | 7 | 0 | 0 | 0 | 0 | yes |
| combined (cycle 2968) | 4 | 4 | 0 | 0 | 0 | 0 | yes |

The tested cadence is identical: 30s cycle, 300s book age, 2x FIFO, 300 quote
conditions and the same shared city-date cap.  The live executor imports the
same quote planner; it does not carry a second implementation.

This proves **quote-intent parity**, not fill parity.  Live maker fills depend
on actual queue position, cancels, partial fills and account-trade confirmation
latency.  There are no live fills yet, so fill-level parity remains unproven.

## Fill and ledger audits

- Low-only: 2 fills, 0 violations, 0 pair-cap violations, 0 fill-size
  violations, 0 unverifiable intervals; ledger replay 0 real mismatches.
- Combined: 113 fills, 0 violations, 0 pair-cap violations, 0 fill-size
  violations.  111 intervals were already pruned, but every booked print was
  still found on the tape (`print_ok=True`); ledger replay 0 real mismatches.
- Full test suite: `691 passed`.
- `python3 -m compileall -q scripts` and `git diff --check`: clean.

## Active data-tree audit

`scripts/audit_active_data.py` at 2026-10-29 00:20 CST:

| input | rows | bad JSON | duplicate full key | crossed/invalid |
|---|---:|---:|---:|---:|
| books | 6,752,242 | 0 | 0 `(condition, ts)` | 0 crossed, 0 invalid price |
| gt prints | 875,686 | 0 | 0 | 0 invalid fields |
| trades prints | 156,838 | 0 | 0 | 0 invalid fields |
| p_yes ledger | 2,364,615 | 0 | 0 | 0 non-finite/invalid probability |
| universe history | 1,793,057 | 0 | 0 per snapshot | 0 asset/condition conflicts |

The settled cache has 20,034 definite resolutions, 0 duplicate keys and 0
non-definite rows.  Raw API cache errors: 0.  All state ledgers together have
0 real replay mismatches and 0 failed states.

Known data limitations remain: 708,754 gt rows and 123,879 trade rows lack an
ingest timestamp; the tape is append-ordered rather than strictly chronological;
and some historical windows have incomplete book coverage.  Those limitations
are why the strict analysis excludes low-coverage windows instead of treating
the whole tape as continuous.

## Final audit

`python3 scripts/final_audit.py --symmetric-only` ends **NOT READY** with two
failures:

1. The old, non-candidate s250 arm has one historical zero-fill provenance flag
   from before the pending-print fix.  It is not the low-only or current
   combined candidate.
2. The live 120h forward gate has not passed.

Everything else passes, including batches, coverage, acceptance, criterion 1,
prereg hashes, ledger, B fill replay, arms, frozen live profile, paper config,
conclusion readiness and supervision.

## Bottom line

The strategy is mechanically ready for **paper and dry-run**, but not for real
money.  Real-money testing should wait for the forward gates and then begin at
the minimum practical size, with live fill reconciliation before any scaling.
