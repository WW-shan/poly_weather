> **Intermediate diagnostic (2026-11-01):** this run enforced the 24-hour entry gate but still used a 300s book age instead of the preregistered 3600s. It is not the final corrected result. See `RESULTS_ENTRY_GATE_BOOKAGE_FIX.md` and `CORRECTION_README.md`.

# Event-Range Pair-Assembly Pilot

> Research-only, partial-coverage pilot. Conversion is not modeled.

## Preregistration

- prereg sha256: `29e772615e9333f83db85418478e13afa8bf3ea79dad5ccf5db77b4a0084e527`
- decision: 30.0h before resolution
- range: contiguous 5 buckets by market-implied YES mid
- minimum book coverage: 70%

## Aggregate

| metric | value |
|---|---:|
| eligible events | 41 |
| events with fills | 41 |
| fills | 540 |
| buy cost | $1,006.25 |
| pair completion | 46.7% |
| merge / buy shares | 29.5% |
| pair cost median | 0.972 |
| pair cost <=1 | 100.0% |
| merge lock | $18.54 |
| residual P&L | $-1.17 |
| unresolved cost | $0.00 |
| net P&L | **$17.37** |
| unit edge | **+0.791c/share** |
| event-bootstrap 95% CI | [$-30.38, $65.19] |
| top-5 event share | 176.4% |
| max event open cost | $19.62 |
| peak aggregate open cost | $343.53 |
| winner in selected range | 1.0 |
| rejected by pair cap | 1,025 |
| rejected by event cap | 0 |

## Event results

| event | coverage | fills | buy | merge | residual | net |
|---|---:|---:|---:|---:|---:|---:|
| highest-temperature-in-manila-on-october-23-2026 | 82% | 12 | $25.25 | $0.25 | $6.79 | $7.03 |
| highest-temperature-in-tel-aviv-on-october-24-2026 | 82% | 5 | $18.52 | $0.00 | $6.48 | $6.48 |
| highest-temperature-in-shanghai-on-october-23-2026 | 82% | 34 | $68.39 | $1.90 | $4.07 | $5.96 |
| highest-temperature-in-madrid-on-october-23-2026 | 91% | 12 | $24.31 | $0.42 | $5.27 | $5.69 |
| highest-temperature-in-atlanta-on-october-23-2026 | 82% | 21 | $49.52 | $0.57 | $4.92 | $5.48 |
| highest-temperature-in-london-on-october-24-2026 | 82% | 6 | $9.53 | $0.00 | $5.47 | $5.47 |
| highest-temperature-in-tokyo-on-october-23-2026 | 91% | 22 | $39.69 | $0.44 | $4.41 | $4.85 |
| highest-temperature-in-paris-on-october-24-2026 | 82% | 9 | $15.51 | $0.33 | $4.16 | $4.49 |
| highest-temperature-in-hong-kong-on-october-24-2026 | 91% | 15 | $35.62 | $0.40 | $3.98 | $4.38 |
| highest-temperature-in-helsinki-on-october-15-2026 | 82% | 12 | $17.42 | $0.35 | $3.41 | $3.76 |
| highest-temperature-in-kuala-lumpur-on-october-23-2026 | 82% | 17 | $32.60 | $0.55 | $2.98 | $3.54 |
| highest-temperature-in-miami-on-october-23-2026 | 73% | 17 | $31.53 | $0.31 | $3.16 | $3.47 |
| highest-temperature-in-singapore-on-october-15-2026 | 91% | 9 | $13.80 | $0.17 | $2.78 | $2.95 |
| highest-temperature-in-seattle-on-october-24-2026 | 91% | 9 | $17.21 | $0.30 | $2.50 | $2.79 |
| highest-temperature-in-manila-on-october-24-2026 | 91% | 4 | $12.40 | $0.04 | $2.56 | $2.60 |
| highest-temperature-in-chongqing-on-october-24-2026 | 82% | 7 | $12.75 | $0.14 | $2.10 | $2.25 |
| highest-temperature-in-busan-on-october-24-2026 | 100% | 16 | $27.79 | $0.51 | $1.70 | $2.21 |
| highest-temperature-in-shanghai-on-october-24-2026 | 73% | 7 | $23.15 | $0.14 | $1.70 | $1.85 |
| highest-temperature-in-shenzhen-on-october-15-2026 | 73% | 21 | $37.75 | $1.66 | $-0.03 | $1.63 |
| highest-temperature-in-taipei-on-october-23-2026 | 100% | 21 | $35.25 | $1.26 | $-0.28 | $0.98 |
| highest-temperature-in-toronto-on-october-23-2026 | 73% | 11 | $24.16 | $0.95 | $-0.11 | $0.85 |
| highest-temperature-in-seoul-on-october-23-2026 | 100% | 37 | $49.04 | $1.93 | $-1.74 | $0.19 |
| highest-temperature-in-london-on-october-23-2026 | 91% | 7 | $16.44 | $0.24 | $-1.68 | $-1.44 |
| highest-temperature-in-beijing-on-october-24-2026 | 73% | 6 | $9.27 | $0.21 | $-1.83 | $-1.62 |
| highest-temperature-in-hong-kong-on-october-23-2026 | 73% | 14 | $23.42 | $0.55 | $-2.22 | $-1.67 |
| highest-temperature-in-nyc-on-october-24-2026 | 82% | 10 | $16.46 | $0.20 | $-2.40 | $-2.20 |
| highest-temperature-in-toronto-on-october-24-2026 | 73% | 12 | $29.42 | $0.24 | $-2.51 | $-2.26 |
| highest-temperature-in-seoul-on-october-24-2026 | 100% | 10 | $18.90 | $0.22 | $-2.60 | $-2.38 |
| highest-temperature-in-tel-aviv-on-october-23-2026 | 82% | 13 | $18.10 | $0.13 | $-2.55 | $-2.43 |
| highest-temperature-in-istanbul-on-october-24-2026 | 100% | 6 | $7.75 | $0.00 | $-2.75 | $-2.75 |
| highest-temperature-in-taipei-on-october-24-2026 | 100% | 13 | $27.79 | $0.53 | $-3.32 | $-2.79 |
| highest-temperature-in-amsterdam-on-october-23-2026 | 100% | 18 | $39.81 | $0.65 | $-3.46 | $-2.81 |
| highest-temperature-in-beijing-on-october-15-2026 | 82% | 20 | $34.67 | $0.82 | $-3.79 | $-2.98 |
| highest-temperature-in-paris-on-october-23-2026 | 100% | 14 | $21.56 | $0.41 | $-3.47 | $-3.06 |
| highest-temperature-in-chicago-on-october-23-2026 | 73% | 23 | $41.50 | $0.55 | $-3.94 | $-3.39 |
| highest-temperature-in-helsinki-on-october-24-2026 | 82% | 11 | $13.44 | $0.33 | $-3.77 | $-3.44 |
| highest-temperature-in-helsinki-on-october-23-2026 | 82% | 8 | $8.46 | $0.07 | $-3.53 | $-3.46 |
| highest-temperature-in-tokyo-on-october-15-2026 | 91% | 7 | $9.45 | $0.09 | $-4.32 | $-4.23 |
| highest-temperature-in-tokyo-on-october-24-2026 | 100% | 10 | $15.11 | $0.33 | $-5.45 | $-5.11 |
| highest-temperature-in-houston-on-october-23-2026 | 82% | 4 | $11.53 | $0.02 | $-6.55 | $-6.53 |
| highest-temperature-in-chongqing-on-october-23-2026 | 73% | 10 | $21.98 | $0.34 | $-7.32 | $-6.98 |

## Limitations

- Conversion is not modeled; this is a direct-BUY approximation.
- Book coverage is partial; only events with enough ladder books are eligible.
- Fill simulation is print-through, not queue-accurate.
- No account-confirmed fills, fees, or queue position.
- A positive result is only a pilot signal, not a production gate.

