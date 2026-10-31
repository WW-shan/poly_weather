> **Correction (2026-11-01):** this run did not enforce the frozen 24-hour entry window and used a 300s book age. It is preserved as historical evidence. The prereg-consistent rerun is in `RESULTS_ENTRY_GATE_BOOKAGE_FIX.md` and gives net **+$4.84**, not the value below. See `CORRECTION_README.md`.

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
| fills | 1,895 |
| buy cost | $3,635.13 |
| pair completion | 79.0% |
| merge / buy shares | 43.6% |
| pair cost median | 0.972 |
| pair cost <=1 | 100.0% |
| merge lock | $136.29 |
| residual P&L | $-140.81 |
| unresolved cost | $0.00 |
| net P&L | **$-4.52** |
| unit edge | **-0.057c/share** |
| event-bootstrap 95% CI | [$-53.34, $45.67] |
| top-5 event share | n/a (net <=0) |
| max event open cost | $19.90 |
| peak aggregate open cost | $301.83 |
| winner in selected range | 1.0 |
| rejected by pair cap | 7,777 |
| rejected by event cap | 11 |

## Event results

| event | coverage | fills | buy | merge | residual | net |
|---|---:|---:|---:|---:|---:|---:|
| highest-temperature-in-beijing-on-october-15-2026 | 82% | 67 | $131.25 | $4.37 | $6.78 | $11.16 |
| highest-temperature-in-london-on-october-24-2026 | 82% | 38 | $76.92 | $1.61 | $5.52 | $7.13 |
| highest-temperature-in-helsinki-on-october-15-2026 | 82% | 50 | $104.34 | $3.12 | $3.72 | $6.85 |
| highest-temperature-in-madrid-on-october-23-2026 | 91% | 33 | $60.37 | $1.71 | $4.85 | $6.56 |
| highest-temperature-in-tokyo-on-october-15-2026 | 91% | 27 | $47.47 | $1.47 | $4.29 | $5.75 |
| highest-temperature-in-helsinki-on-october-24-2026 | 82% | 48 | $81.51 | $5.63 | $-2.14 | $3.49 |
| highest-temperature-in-hong-kong-on-october-24-2026 | 91% | 81 | $159.59 | $7.51 | $-4.12 | $3.39 |
| highest-temperature-in-chongqing-on-october-24-2026 | 82% | 60 | $110.00 | $9.50 | $-6.16 | $3.34 |
| highest-temperature-in-amsterdam-on-october-23-2026 | 100% | 70 | $136.51 | $6.60 | $-3.61 | $2.99 |
| highest-temperature-in-miami-on-october-23-2026 | 73% | 24 | $47.92 | $0.84 | $1.23 | $2.08 |
| highest-temperature-in-shanghai-on-october-24-2026 | 73% | 95 | $201.83 | $6.64 | $-4.66 | $1.98 |
| highest-temperature-in-seattle-on-october-24-2026 | 91% | 74 | $154.61 | $3.42 | $-2.21 | $1.20 |
| highest-temperature-in-hong-kong-on-october-23-2026 | 73% | 61 | $115.84 | $4.44 | $-3.48 | $0.97 |
| highest-temperature-in-nyc-on-october-24-2026 | 82% | 50 | $102.53 | $1.64 | $-0.68 | $0.96 |
| highest-temperature-in-busan-on-october-24-2026 | 100% | 82 | $154.63 | $6.93 | $-6.10 | $0.83 |
| highest-temperature-in-shanghai-on-october-23-2026 | 82% | 75 | $148.58 | $6.40 | $-5.64 | $0.76 |
| highest-temperature-in-tel-aviv-on-october-24-2026 | 82% | 26 | $43.54 | $3.58 | $-3.12 | $0.46 |
| highest-temperature-in-london-on-october-23-2026 | 91% | 50 | $99.70 | $4.13 | $-3.82 | $0.30 |
| highest-temperature-in-taipei-on-october-23-2026 | 100% | 53 | $96.02 | $4.34 | $-4.14 | $0.20 |
| highest-temperature-in-helsinki-on-october-23-2026 | 82% | 43 | $72.73 | $3.12 | $-3.03 | $0.09 |
| highest-temperature-in-seoul-on-october-24-2026 | 100% | 85 | $170.51 | $6.03 | $-6.38 | $-0.35 |
| highest-temperature-in-kuala-lumpur-on-october-23-2026 | 82% | 52 | $92.38 | $3.78 | $-4.43 | $-0.65 |
| highest-temperature-in-tokyo-on-october-23-2026 | 91% | 58 | $102.51 | $2.51 | $-3.28 | $-0.77 |
| highest-temperature-in-chicago-on-october-23-2026 | 73% | 28 | $52.48 | $0.76 | $-1.77 | $-1.01 |
| highest-temperature-in-tel-aviv-on-october-23-2026 | 82% | 35 | $61.88 | $3.50 | $-4.70 | $-1.20 |
| highest-temperature-in-seoul-on-october-23-2026 | 100% | 71 | $109.34 | $4.00 | $-5.33 | $-1.33 |
| highest-temperature-in-toronto-on-october-23-2026 | 73% | 17 | $40.40 | $1.10 | $-3.28 | $-2.17 |
| highest-temperature-in-toronto-on-october-24-2026 | 73% | 16 | $33.61 | $0.50 | $-2.83 | $-2.33 |
| highest-temperature-in-istanbul-on-october-24-2026 | 100% | 16 | $23.61 | $1.53 | $-3.95 | $-2.42 |
| highest-temperature-in-shenzhen-on-october-15-2026 | 73% | 41 | $83.67 | $3.78 | $-6.23 | $-2.44 |
| highest-temperature-in-paris-on-october-24-2026 | 82% | 43 | $91.24 | $2.14 | $-4.88 | $-2.74 |
| highest-temperature-in-atlanta-on-october-23-2026 | 82% | 49 | $113.93 | $1.51 | $-4.44 | $-2.93 |
| highest-temperature-in-manila-on-october-23-2026 | 82% | 43 | $82.10 | $2.96 | $-5.92 | $-2.96 |
| highest-temperature-in-manila-on-october-24-2026 | 91% | 25 | $40.77 | $0.69 | $-3.87 | $-3.19 |
| highest-temperature-in-paris-on-october-23-2026 | 100% | 27 | $46.65 | $1.07 | $-4.72 | $-3.65 |
| highest-temperature-in-tokyo-on-october-24-2026 | 100% | 16 | $27.02 | $0.59 | $-5.48 | $-4.90 |
| highest-temperature-in-taipei-on-october-24-2026 | 100% | 29 | $59.68 | $1.56 | $-6.62 | $-5.07 |
| highest-temperature-in-beijing-on-october-24-2026 | 73% | 61 | $111.89 | $3.98 | $-9.10 | $-5.12 |
| highest-temperature-in-chongqing-on-october-23-2026 | 73% | 32 | $63.36 | $4.92 | $-10.27 | $-5.35 |
| highest-temperature-in-houston-on-october-23-2026 | 82% | 16 | $31.74 | $0.51 | $-7.25 | $-6.74 |
| highest-temperature-in-singapore-on-october-15-2026 | 91% | 28 | $50.48 | $1.84 | $-9.55 | $-7.71 |

## Limitations

- Conversion is not modeled; this is a direct-BUY approximation.
- Book coverage is partial; only events with enough ladder books are eligible.
- Fill simulation is print-through, not queue-accurate.
- No account-confirmed fills, fees, or queue position.
- A positive result is only a pilot signal, not a production gate.

