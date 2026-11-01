# Conversion-Aware Selected-Range NO Basket Backtest

- **Prereg SHA-256:** `bfac13c51ac158b23e6e4094f52e25cd6f12d4678e44c04741344a8260b7927b`
- **Sample:** 2026-10-22 to 2026-10-25
- **Status:** research only; production remains **NO-GO**.

## Aggregate

| metric | value |
|---|---:|
| eligible_events | 107 |
| traded_events | 107 |
| completed_baskets | 51 |
| fills | 539 |
| buy_shares | 2264.2211639999996 |
| buy_cost | 1773.7683930940002 |
| net_pnl | -16.112811094 |
| unit_edge_c | -0.7116270861780534 |
| event_ci95 | [-0.304547255906542, 0.017246868635514032] |
| all_unresolved_loss | -753.7683930940002 |
| all_unresolved_win | -16.112811094 |
| top5_event_share | -0.8244706601783981 |
| positive_dates | 1 |

## Dates

| date | events | completed | net P&L |
|---|---:|---:|---:|
| 2026-10-22 | 31 | 17 | -11.94 |
| 2026-10-23 | 25 | 15 | -1.63 |
| 2026-10-24 | 21 | 5 | +2.68 |
| 2026-10-25 | 30 | 14 | -5.22 |

## Event results

| event | date | completed | fills | net P&L | unresolved tail |
|---|---|---|---:|---:|---:|
| highest-temperature-in-amsterdam-on-october-23-2026 | 2026-10-23 | True | 5 | +0.13 | 0.00 |
| highest-temperature-in-ankara-on-october-22-2026 | 2026-10-22 | True | 5 | -0.16 | 0.00 |
| highest-temperature-in-ankara-on-october-23-2026 | 2026-10-23 | False | 4 | -0.15 | 0.00 |
| highest-temperature-in-ankara-on-october-25-2026 | 2026-10-25 | False | 4 | +1.11 | 0.00 |
| highest-temperature-in-atlanta-on-october-23-2026 | 2026-10-23 | True | 5 | -0.02 | 0.00 |
| highest-temperature-in-atlanta-on-october-25-2026 | 2026-10-25 | False | 4 | -0.07 | 0.00 |
| highest-temperature-in-austin-on-october-22-2026 | 2026-10-22 | True | 7 | -0.52 | 0.00 |
| highest-temperature-in-beijing-on-october-22-2026 | 2026-10-22 | True | 5 | +0.04 | 0.00 |
| highest-temperature-in-beijing-on-october-24-2026 | 2026-10-24 | False | 2 | +2.39 | 0.00 |
| highest-temperature-in-beijing-on-october-25-2026 | 2026-10-25 | True | 6 | -0.03 | 0.00 |
| highest-temperature-in-buenos-aires-on-october-22-2026 | 2026-10-22 | False | 4 | -1.27 | 0.00 |
| highest-temperature-in-busan-on-october-22-2026 | 2026-10-22 | True | 6 | -0.16 | 0.00 |
| highest-temperature-in-busan-on-october-24-2026 | 2026-10-24 | False | 5 | -0.12 | 0.00 |
| highest-temperature-in-cape-town-on-october-25-2026 | 2026-10-25 | False | 3 | -0.21 | 0.00 |
| highest-temperature-in-chengdu-on-october-22-2026 | 2026-10-22 | True | 5 | -0.84 | 0.00 |
| highest-temperature-in-chengdu-on-october-24-2026 | 2026-10-24 | False | 6 | -0.21 | 0.00 |
| highest-temperature-in-chicago-on-october-23-2026 | 2026-10-23 | False | 4 | -0.18 | 0.00 |
| highest-temperature-in-chicago-on-october-25-2026 | 2026-10-25 | False | 5 | -0.06 | 0.00 |
| highest-temperature-in-chongqing-on-october-22-2026 | 2026-10-22 | False | 4 | -0.02 | 0.00 |
| highest-temperature-in-chongqing-on-october-23-2026 | 2026-10-23 | True | 5 | +0.05 | 0.00 |
| highest-temperature-in-chongqing-on-october-24-2026 | 2026-10-24 | False | 4 | -0.82 | 0.00 |
| highest-temperature-in-chongqing-on-october-25-2026 | 2026-10-25 | True | 5 | -0.43 | 0.00 |
| highest-temperature-in-dallas-on-october-22-2026 | 2026-10-22 | False | 5 | -0.34 | 0.00 |
| highest-temperature-in-dallas-on-october-25-2026 | 2026-10-25 | False | 3 | -0.90 | 0.00 |
| highest-temperature-in-denver-on-october-22-2026 | 2026-10-22 | False | 4 | -0.95 | 0.00 |
| highest-temperature-in-guangzhou-on-october-22-2026 | 2026-10-22 | True | 6 | +0.03 | 0.00 |
| highest-temperature-in-guangzhou-on-october-25-2026 | 2026-10-25 | False | 3 | -0.36 | 0.00 |
| highest-temperature-in-helsinki-on-october-22-2026 | 2026-10-22 | True | 9 | -0.31 | 0.00 |
| highest-temperature-in-helsinki-on-october-23-2026 | 2026-10-23 | False | 2 | -1.47 | 0.00 |
| highest-temperature-in-helsinki-on-october-24-2026 | 2026-10-24 | False | 2 | -0.16 | 0.00 |
| highest-temperature-in-helsinki-on-october-25-2026 | 2026-10-25 | True | 6 | -0.20 | 0.00 |
| highest-temperature-in-hong-kong-on-october-22-2026 | 2026-10-22 | True | 6 | +0.14 | 0.00 |
| highest-temperature-in-hong-kong-on-october-23-2026 | 2026-10-23 | True | 6 | -0.32 | 0.00 |
| highest-temperature-in-hong-kong-on-october-24-2026 | 2026-10-24 | True | 5 | +0.06 | 0.00 |
| highest-temperature-in-hong-kong-on-october-25-2026 | 2026-10-25 | False | 4 | -0.02 | 0.00 |
| highest-temperature-in-houston-on-october-22-2026 | 2026-10-22 | False | 4 | -0.53 | 0.00 |
| highest-temperature-in-houston-on-october-23-2026 | 2026-10-23 | False | 3 | -0.30 | 0.00 |
| highest-temperature-in-istanbul-on-october-22-2026 | 2026-10-22 | True | 5 | -1.67 | 0.00 |
| highest-temperature-in-istanbul-on-october-24-2026 | 2026-10-24 | False | 3 | -0.66 | 0.00 |
| highest-temperature-in-istanbul-on-october-25-2026 | 2026-10-25 | False | 4 | -0.31 | 0.00 |
| highest-temperature-in-jeddah-on-october-24-2026 | 2026-10-24 | False | 5 | -0.22 | 0.00 |
| highest-temperature-in-karachi-on-october-25-2026 | 2026-10-25 | True | 5 | -0.20 | 0.00 |
| highest-temperature-in-kuala-lumpur-on-october-22-2026 | 2026-10-22 | False | 5 | +0.00 | 0.00 |
| highest-temperature-in-kuala-lumpur-on-october-23-2026 | 2026-10-23 | True | 5 | -0.02 | 0.00 |
| highest-temperature-in-london-on-october-23-2026 | 2026-10-23 | False | 4 | -0.20 | 0.00 |
| highest-temperature-in-london-on-october-24-2026 | 2026-10-24 | False | 4 | +3.11 | 0.00 |
| highest-temperature-in-los-angeles-on-october-22-2026 | 2026-10-22 | False | 4 | -0.64 | 0.00 |
| highest-temperature-in-los-angeles-on-october-25-2026 | 2026-10-25 | False | 5 | -0.12 | 0.00 |
| highest-temperature-in-madrid-on-october-23-2026 | 2026-10-23 | True | 5 | +0.20 | 0.00 |
| highest-temperature-in-madrid-on-october-25-2026 | 2026-10-25 | False | 3 | -0.07 | 0.00 |
| highest-temperature-in-manila-on-october-23-2026 | 2026-10-23 | True | 8 | -0.16 | 0.00 |
| highest-temperature-in-manila-on-october-24-2026 | 2026-10-24 | False | 4 | +0.96 | 0.00 |
| highest-temperature-in-manila-on-october-25-2026 | 2026-10-25 | True | 5 | +0.00 | 0.00 |
| highest-temperature-in-mexico-city-on-october-22-2026 | 2026-10-22 | True | 5 | -0.28 | 0.00 |
| highest-temperature-in-mexico-city-on-october-23-2026 | 2026-10-23 | True | 5 | +0.17 | 0.00 |
| highest-temperature-in-mexico-city-on-october-25-2026 | 2026-10-25 | False | 6 | -0.96 | 0.00 |
| highest-temperature-in-miami-on-october-22-2026 | 2026-10-22 | False | 3 | -0.55 | 0.00 |
| highest-temperature-in-miami-on-october-23-2026 | 2026-10-23 | False | 5 | +0.16 | 0.00 |
| highest-temperature-in-miami-on-october-25-2026 | 2026-10-25 | False | 5 | -0.32 | 0.00 |
| highest-temperature-in-milan-on-october-22-2026 | 2026-10-22 | True | 5 | -0.28 | 0.00 |
| highest-temperature-in-milan-on-october-23-2026 | 2026-10-23 | True | 6 | -0.02 | 0.00 |
| highest-temperature-in-milan-on-october-24-2026 | 2026-10-24 | False | 4 | +0.13 | 0.00 |
| highest-temperature-in-milan-on-october-25-2026 | 2026-10-25 | True | 5 | -0.33 | 0.00 |
| highest-temperature-in-munich-on-october-22-2026 | 2026-10-22 | True | 6 | +0.39 | 0.00 |
| highest-temperature-in-munich-on-october-25-2026 | 2026-10-25 | True | 6 | -0.11 | 0.00 |
| highest-temperature-in-nyc-on-october-24-2026 | 2026-10-24 | False | 8 | -0.22 | 0.00 |
| highest-temperature-in-panama-city-on-october-22-2026 | 2026-10-22 | True | 6 | -0.35 | 0.00 |
| highest-temperature-in-panama-city-on-october-23-2026 | 2026-10-23 | True | 6 | -0.12 | 0.00 |
| highest-temperature-in-paris-on-october-22-2026 | 2026-10-22 | False | 4 | -0.04 | 0.00 |
| highest-temperature-in-paris-on-october-23-2026 | 2026-10-23 | True | 6 | -0.34 | 0.00 |
| highest-temperature-in-paris-on-october-24-2026 | 2026-10-24 | False | 4 | +0.00 | 0.00 |
| highest-temperature-in-paris-on-october-25-2026 | 2026-10-25 | False | 5 | -0.29 | 0.00 |
| highest-temperature-in-qingdao-on-october-22-2026 | 2026-10-22 | False | 6 | +0.26 | 0.00 |
| highest-temperature-in-sao-paulo-on-october-25-2026 | 2026-10-25 | False | 1 | -4.06 | 0.00 |
| highest-temperature-in-seattle-on-october-22-2026 | 2026-10-22 | True | 5 | -0.46 | 0.00 |
| highest-temperature-in-seattle-on-october-24-2026 | 2026-10-24 | False | 8 | -0.52 | 0.00 |
| highest-temperature-in-seattle-on-october-25-2026 | 2026-10-25 | False | 4 | +4.33 | 0.00 |
| highest-temperature-in-seoul-on-october-23-2026 | 2026-10-23 | True | 7 | -0.08 | 0.00 |
| highest-temperature-in-seoul-on-october-24-2026 | 2026-10-24 | True | 5 | -0.05 | 0.00 |
| highest-temperature-in-seoul-on-october-25-2026 | 2026-10-25 | False | 4 | -0.15 | 0.00 |
| highest-temperature-in-shanghai-on-october-23-2026 | 2026-10-23 | True | 7 | -0.70 | 0.00 |
| highest-temperature-in-shanghai-on-october-24-2026 | 2026-10-24 | False | 5 | -0.99 | 0.00 |
| highest-temperature-in-shanghai-on-october-25-2026 | 2026-10-25 | True | 5 | -0.50 | 0.00 |
| highest-temperature-in-shenzhen-on-october-22-2026 | 2026-10-22 | False | 4 | -0.44 | 0.00 |
| highest-temperature-in-shenzhen-on-october-23-2026 | 2026-10-23 | False | 2 | +2.09 | 0.00 |
| highest-temperature-in-shenzhen-on-october-24-2026 | 2026-10-24 | False | 3 | +1.36 | 0.00 |
| highest-temperature-in-singapore-on-october-23-2026 | 2026-10-23 | True | 5 | -0.32 | 0.00 |
| highest-temperature-in-singapore-on-october-25-2026 | 2026-10-25 | True | 5 | -0.28 | 0.00 |
| highest-temperature-in-taipei-on-october-22-2026 | 2026-10-22 | True | 6 | -0.43 | 0.00 |
| highest-temperature-in-taipei-on-october-23-2026 | 2026-10-23 | True | 7 | +0.00 | 0.00 |
| highest-temperature-in-taipei-on-october-24-2026 | 2026-10-24 | False | 4 | -0.63 | 0.00 |
| highest-temperature-in-taipei-on-october-25-2026 | 2026-10-25 | True | 5 | -0.18 | 0.00 |
| highest-temperature-in-tel-aviv-on-october-23-2026 | 2026-10-23 | False | 7 | -0.01 | 0.00 |
| highest-temperature-in-tel-aviv-on-october-24-2026 | 2026-10-24 | True | 7 | -0.35 | 0.00 |
| highest-temperature-in-tel-aviv-on-october-25-2026 | 2026-10-25 | True | 10 | +0.14 | 0.00 |
| highest-temperature-in-tokyo-on-october-22-2026 | 2026-10-22 | True | 10 | -0.58 | 0.00 |
| highest-temperature-in-tokyo-on-october-23-2026 | 2026-10-23 | False | 7 | -0.11 | 0.00 |
| highest-temperature-in-tokyo-on-october-24-2026 | 2026-10-24 | True | 7 | -0.36 | 0.00 |
| highest-temperature-in-tokyo-on-october-25-2026 | 2026-10-25 | True | 5 | -0.17 | 0.00 |
| highest-temperature-in-toronto-on-october-22-2026 | 2026-10-22 | True | 5 | -0.03 | 0.00 |
| highest-temperature-in-toronto-on-october-23-2026 | 2026-10-23 | False | 3 | +0.09 | 0.00 |
| highest-temperature-in-toronto-on-october-24-2026 | 2026-10-24 | True | 9 | -0.03 | 0.00 |
| highest-temperature-in-warsaw-on-october-22-2026 | 2026-10-22 | False | 6 | -0.34 | 0.00 |
| highest-temperature-in-warsaw-on-october-25-2026 | 2026-10-25 | True | 6 | +0.13 | 0.00 |
| highest-temperature-in-wellington-on-october-22-2026 | 2026-10-22 | False | 6 | -0.13 | 0.00 |
| highest-temperature-in-wuhan-on-october-22-2026 | 2026-10-22 | False | 3 | -1.46 | 0.00 |
| highest-temperature-in-wuhan-on-october-25-2026 | 2026-10-25 | True | 5 | -0.62 | 0.00 |
