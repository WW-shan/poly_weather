# Target A — Economic Ledger and Durability Audit

- **Target:** `0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`
- **Audit date:** 2026-10-30 (Asia/Shanghai)
- **Agent:** A
- **Scope:** read-only inspection of the named target snapshots, scripts, and end-horizon reports. The only file written by this audit is this report.
- **Question:** Is a wallet-level profit of roughly **+$32K to +$38K** credible, how much is stable versus tail, and what would be required to call it durable?

## 1. Verdict

**Verdict: PLAUSIBLE BUT NOT DURABLE-PROVEN. The low-$30K mark-to-market result is credible on the available API snapshots; +$38K is not reproduced; wallet-level cash profit is not independently proven.**

The defensible economic P&L range is **+$31,702.53 to +$33,644.92**, with a best-effort mixed-snapshot estimate of **+$32,907.75**. This is a range of **+$31.7K to +$33.6K**, not an audited cash balance.

The evidence supports:

1. **A positive wallet-level economic P&L around +$32K to +$34K** when closed-position `realizedPnl` is combined with the last complete open-position mark, after removing open assets that now appear in closed history.
2. **A smaller repeatable statistical core**: clean single-leg NO 0.80–0.95 has **+$8,220.80** of strict 0/1 settlement counterfactual P&L on **113,693 shares** (**+7.23c/share**) and is positive in **6/6 months**, but only **+$2,366.01 (+2.08c/share)** in the target's own `realizedPnl`. This subset is not additive to wallet P&L.
3. **A positive sampled operating reconstruction** of **+$19,322 (+1.02c/share)** across 65 full-day activity windows, positive in every sampled month, but this is a selected, incomplete window set, not a lifetime cash ledger.
4. **Heavy whole-book dependence on the best conditions**: removing the top 1% of conditions in each month turns the six-month all-mark result from **+$33,644.22** into **−$21,799.09**. The top 1% set contains 580 conditions and contributes **$55,443.30**; the top 5% set contains 2,893 conditions and contributes **$159,213.45**, leaving **−$125,569.23**.
5. **The true cash path and true max drawdown are not observable.** Expiry-cohort drawdown is only **−$646.45**, while ordering closed rows by API timestamp gives **−$11,891.63**. Neither is a reconciled cash ledger.

**Confidence:** high in the arithmetic and in the accounting/data limitations; medium that a positive mid-$30K economic P&L existed on the snapshots; low that this is durable, fee-net, cash-settled wallet profit; very low in a +$38K claim.

**For an underwriting decision, use ~$32K as a ceiling for observed economic P&L and ~$8K as the best-supported repeatable carry, not $32K–$38K as durable cash profit.**

## 2. Input inventory, schemas, counts, and hashes

All three position files have one JSON schema each, zero malformed JSON lines, zero duplicate `asset` values, and every row has the target wallet address. Closed and open schemas differ.

| Input | Rows | Unique assets | Unique conditions | SHA-256 | Status / as-of |
|---|---:|---:|---:|---|---|
| `data/target_closed.jsonl` | 58,678 | 58,678 | 42,864 | `448774a5f8b61612faea67d3daa92aefbcdd68c2dfe78957a3b4bb838c610473` | Older cumulative closed history; includes one bad `endDate=1970-01-01` row worth +$1.55 |
| `data/target_closed_2026-10-28.jsonl` | 64,970 | 64,970 | 46,125 | `5ca3061fcf1d8e7c6086d2dee6e0d9fcbc3566bf40f8e9e72d5c49216da17962` | Fresh closed snapshot, mtime 2026-10-28 18:40 CST; not a union with the older file |
| Closed union used here | 66,256 | 66,256 | 47,270 | computed, no file written | Fresh row preferred for common assets; older-only rows retained |
| `data/target_open.jsonl` | 21,998 | 21,998 | 21,947 | `596f85ed62cb69ae96c29173adb19071ce67d99eaad8cc3b0e81b2eff76ddb8c` | Last complete open snapshot, approximately 2026-10-24/25 CST |
| `data/research/_quarantine_2026-10-28/target_open_2026-10-28.incomplete.jsonl` | 17,649 | 17,649 | — | `b923858ec959309a9a49cea2048891c48887e0e9f38b0e08afc0c85b4a6d01d8` | Fresh but incomplete; sensitivity only, never a total |
| `data/settled_cache.json` | 20,498 entries | — | — | current `8da99cdf63aaadd6e9d5f52dd935d1b9c0a563d88ed7ae6cfad4131e1f847a22`; manifest says `8cbb7d9e9fbe909f8eea4591ffd531988804966d48c7a8cdef884e7d84c44d16` | **Manifest mismatch:** file mtime 2026-10-30 16:21 CST is after the 16:18 manifest; activity results are not reproducible against the listed manifest hash |

The fresh closed file is not a superset of the older closed file:

- 57,392 assets are common.
- 7,578 assets are fresh-only.
- 1,286 older assets are missing from the fresh snapshot, worth **+$2,146.56 realizedPnl**.
- 530 common assets changed values, netting **−$641.32 realizedPnl**.
- Older closed total: **+$49,519.81**.
- Fresh closed total: **+$63,588.12**.
- Retained older-only rows bring the closed union to **+$65,734.68**.

This is why the fresh file alone cannot be treated as lifetime history. The API is not append-only and can stop returning previously closed/redeemed rows.

### Activity-window inventory

- 79 JSONL files, 478,230,032 bytes.
- 545,507 physical rows; 531,507 unique rows after exact-key deduplication; 14,000 duplicate rows across overlapping windows.
- 0 malformed JSON lines; all rows belong to the target wallet.
- 65 exact `*_24h.jsonl` files, 4 `*_24h_expanded.jsonl` files, and 10 shorter files.
- Observed timestamp range: 2026-05-05T12:00:20Z to 2026-10-25T09:59:57Z.
- 102 distinct UTC dates with at least one print out of 174 calendar days in that range, i.e. **58.6% of dates represented**. This is not a continuous tape.
- Directory-manifest hash over sorted per-file SHA-256 lines: `82f71298d493271aa06f22878e63632b4e226654d0035bd5e14f1d12f5207e2e`.

Activity record types are `TRADE`, `MERGE`, `CONVERSION`, `REDEEM`, `MAKER_REBATE`, `TAKER_REBATE`, and `REWARD`. There is no explicit per-trade fee field in the activity schema.

## 3. Accounting rules and what each number means

### 3.1 Closed realized P&L

For a closed leg:

```text
closed P&L = realizedPnl
```

`realizedPnl` is the API's realized P&L for that position/token. It already embeds cash from structural exits such as MERGE and CONVERSION. Summing it by token/condition is the correct way to avoid adding those exits a second time.

It is **not** the same as:

- cash withdrawals,
- cash currently in the wallet,
- gross sale proceeds,
- settlement value if the position had been held,
- a fee-net bank statement.

The closed union reports **+$65,734.68** realized P&L over 66,256 rows. Of that, **+$65,733.98** belongs to May–October 2026 by `endDate`; one 1970 row and a few outside-window rows account for the remainder.

### 3.2 Open marks

For an open position:

```text
open total = realizedPnl + cashPnl
           = realizedPnl + currentValue - initialValue
```

The open mark is not settlement. The last complete open snapshot reports:

- total open mark: **−$16,035.79**,
- open `realizedPnl`: **+$145,118.60**,
- open unrealized/cash component: **−$161,154.39**,
- open initial cost: **$168,736.42**,
- open current value: **$7,582.06**.

When open assets that now appear in the closed union are removed to prevent double counting, the remaining open tail is:

- 15,318 positions,
- realized **+$74,035.16**,
- cost **$107,860.84**,
- current mark **$1,735.92**,
- total **−$32,089.77**.

A best-effort union of the old complete open snapshot plus the fresh incomplete snapshot, preferring fresh rows and excluding closed assets, gives:

- 17,451 positions,
- realized **+$81,622.09**,
- cost **$119,467.90**,
- current mark **$5,018.90**,
- total **−$32,826.93**.

This second figure is a sensitivity, not a complete snapshot. The fresh incomplete file has only 17,649 rows versus the older complete file's 21,998.

### 3.3 Raw settlement counterfactual

For a closed token, the naive hold-to-current-price counterfactual is:

```text
raw settlement = totalBought * (curPrice - avgPrice)
```

For the closed union this is **+$127,788.54**, versus **+$65,734.68** in `realizedPnl`.

This raw number is **not additive across conditions** and is not a feasible wallet P&L. CONVERSION moves value between adjacent conditions, MERGE changes token inventory, and `totalBought/avgPrice` can span multiple buy/merge/conversion cycles. The existing `target_accounting_2026-10-24.json` reaches the same conclusion with older data.

The open raw mark for the last complete open remainder is **−$106,124.93** (`currentValue − initialValue`). It is also not final settlement.

**Do not add closed raw settlement and open raw mark.** They are different as-of dates and different accounting bases. The meaningful raw subset is the clean single-leg NO band described in §5.

### 3.4 MERGE, CONVERSION, REDEEM, SELL, and BUY flows

Observed flows across all 79 deduplicated activity windows:

| Event | Rows | USDC | Shares/units |
|---|---:|---:|---:|
| BUY | 389,677 | $1,097,111.83 | 1,997,444.19 shares |
| SELL | 29,225 | $91,231.71 | 171,191.38 shares |
| MERGE | 81,034 | $698,790.42 | 698,790.42 |
| CONVERSION | 19,474 | $183,598.29 | 161,372.42 |
| REDEEM | 11,970 | $134,271.71 | 349,063.14 |
| MAKER_REBATE | 64 | $3,114.72 | $3,114.72 |
| TAKER_REBATE | 60 | $313.04 | $313.04 |
| REWARD | 3 | $394.92 | $394.92 |

Gross observed inflows: **$1,111,714.81**. Net observed cash balance after buys: **+$14,602.98**. This is **not profit**: buys create inventory, the windows are selected and non-contiguous, and the observation is not a complete account ledger.

MERGE is `1 YES + 1 NO -> $1` inventory conversion, not a $1 profit per share. CONVERSION is also a value-transfer event. `usdcSize` for these rows is a cash-flow amount, not margin.

### 3.5 Fees and rewards

- Activity schemas expose no explicit fee or fee-rate field.
- The open snapshot exposes `entryFeesUsdc`: **$283.98124** across 2,869 positions. Whether the API's `cashPnl` already includes that amount cannot be established from this schema alone.
- The closed schema has no fee field, so lifetime fee-net P&L cannot be proven.
- Observed rebates/rewards in the sampled activity windows total **$3,822.68** ($3,114.72 maker + $313.04 taker + $394.92 reward), about 34.8 bp of observed sampled buy volume.
- The older 22-window report found maker rebate near 29.5 bp and rewards almost nil. Rewards/rebates are a small supplement, not the source of the ~$32K result, but they cannot be audited over the full lifetime from the current data.

## 4. Closed/open reconciliation and the $32K–$38K question

| Construction | Closed component | Open component | Total | Assessment |
|---|---:|---:|---:|---|
| Fresh closed + last complete open remainder | +$63,588.12 | −$31,885.60 | **+$31,702.53** | Conservative; drops 1,286 older-only closed rows |
| Older closed + last complete open remainder, overlap removed | +$49,519.81 | −$17,554.62 | **+$31,965.19** | Consistent older snapshot |
| Closed union + last complete open remainder | +$65,734.68 | −$32,089.77 | **+$33,644.92** | Best lifetime closed history plus stale open mark |
| Closed union + best-effort open union | +$65,734.68 | −$32,826.93 | **+$32,907.75** | Best current mixed-snapshot estimate, but open is incomplete |
| Naive fresh closed + full old open, no overlap removal | +$63,588.12 | −$16,035.79 | +$47,552.33 | **Rejected:** 6,650 open assets are already in the fresh closed file |

The defensible range is therefore **+$31,702.53 to +$33,644.92**. The best-effort central estimate is **+$32,907.75**. A +$38K claim is not supported by any non-double-counted construction in the current files.

The naive +$47.5K construction demonstrates the main double-counting failure mode: 6,680 open assets overlap the closed union, of which 6,650 are the same condition/side. Those open rows represent positions that subsequently closed or otherwise appeared in closed history.

## 5. Monthly profitability and concentration

Monthly assignment below uses `endDate`; this is a cohort view, not the date cash hit the wallet. `all` combines closed-union realized P&L with the last complete open remainder. Conditions are removed within each month: top 1% or top 5% by that month's P&L.

| Month | Conditions | Closed realized | Closed ex-top1% | Closed ex-top5% | All mark | All ex-top1% | All ex-top5% |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2026-05 | 1,099 | +$2,273.01 | +$1,559.40 | +$571.73 | +$2,273.01 | +$1,559.40 | +$571.73 |
| 2026-06 | 1,594 | +$2,354.99 | +$1,855.32 | +$758.55 | +$2,354.99 | +$1,855.32 | +$758.55 |
| 2026-07 | 8,416 | +$7,489.49 | +$2,819.00 | −$5,369.41 | +$7,489.49 | +$2,819.00 | −$5,369.41 |
| 2026-08 | 14,773 | +$5,906.51 | −$5,588.15 | −$27,745.61 | +$5,865.72 | −$5,628.94 | −$27,786.40 |
| 2026-09 | 16,467 | +$30,198.67 | +$9,850.95 | −$31,165.72 | +$9,800.18 | −$10,547.53 | −$51,588.92 |
| 2026-10 | 15,469 | +$17,511.32 | −$228.63 | −$30,026.98 | +$5,860.83 | −$11,856.33 | −$42,154.78 |
| **Six-month total** | **57,818** | **+$65,733.98** | **+$10,267.89** | **−$92,977.44** | **+$33,644.22** | **−$21,799.09** | **−$125,569.23** |

Key concentration facts:

- Top 1% per month: **580 conditions**, **+$55,443.30** contribution to the all-mark total.
- Top 5% per month: **2,893 conditions**, **+$159,213.45** contribution.
- After removing top 1% conditions, only May–July remain positive; August–October are negative.
- After removing top 5% conditions, only May–June remain positive.
- The concentration is not one single jackpot: event-level top 1 is only **0.64%** of all-mark P&L and top 5 events are **2.86%**. The tail is a broad set of winning paired/selection conditions, offset by many losing single-leg and open-tail conditions.

The September increase versus older reports is real in the current closed snapshots: the fresh file adds 7,578 rows, and the closed union raises September realized P&L from the older-snapshot figure of **+$17,425.98** to **+$30,198.67**. The older report understates closed September, but the all-mark ex-top1 conclusion remains negative for August–October.

### Strict clean single-leg NO subset

Definition: closed book contains only NO for the condition; the condition is absent from the last complete open snapshot; `curPrice` is exactly 0 or 1. Cost is `totalBought * avgPrice`; settlement is `totalBought * (curPrice - avgPrice)`. This is a counterfactual subset, not target cash.

| Band | Conditions | Shares | Realized | Realized c/share | Settlement | Settlement c/share | Positive months |
|---|---:|---:|---:|---:|---:|---:|---:|
| NO 0.80–0.90 | 1,353 | 68,355 | +$2,523.87 | +3.69c | +$5,408.18 | +7.91c | 6/6 |
| NO 0.90–0.95 | 946 | 45,338 | −$157.86 | −0.35c | +$2,812.62 | +6.20c | 6/6 |
| NO 0.80–0.95 | 2,299 | 113,693 | +$2,366.01 | +2.08c | +$8,220.80 | +7.23c | 6/6 |
| NO 0.95–1.00 | 778 | 28,610 | −$1,123.63 | −3.93c | +$788.09 | +2.75c | 4/4 |

The 0.80–0.95 band is the strongest repeatable statistical prior. The strict settlement filter excludes 88 non-final conditions / 3,052 shares. Even here:

- The **+$8.22K** settlement result is a hold-to-resolution counterfactual, not target realized cash.
- The target's own realized result for the same band is only **+$2.37K**.
- This band cannot be added to the wallet total because it overlaps closed conditions and because raw settlement is not additive when conversions move value.
- A fresh-data 30-day rolling stress gives median **+7.48c**, p05 **+2.79c**, and worst **+1.79c**; the tail risk is not zero, and the p05 is below the repository's 4c durability gate.

## 6. Activity-based operating reconstruction

Running `target_activity_econ.py` on the 65 exact full-day windows gives a separate, descriptive reconstruction:

- 21,575 resolved conditions,
- 1,894,375 buy shares,
- $1,046,299 buy cost,
- 98.9% cost coverage,
- 619 unresolved conditions / $11,756 cost excluded,
- pair lock **+$8,861**,
- residual YES **−$1,438**,
- residual NO **+$11,899**,
- total **+$19,322 (+1.02c/share)**,
- unresolved event bounds **+$15,645 to +$32,108**,
- 5,044 events, 2,765 positive,
- top event **$204** and top five events **$943**, only 1.1% / 4.9% of the known total.

By sampled month:

| Month | Full-day windows | Buy cost | Buy shares | Reconstructed P&L | c/share |
|---|---:|---:|---:|---:|---:|
| 2026-05 | 5 | $1,161 | 3,952 | +$209 | +5.29c |
| 2026-06 | 6 | $6,757 | 17,531 | +$784 | +4.47c |
| 2026-07 | 12 | $90,148 | 146,126 | +$1,300 | +0.89c |
| 2026-08 | 12 | $212,886 | 385,114 | +$5,833 | +1.51c |
| 2026-09 | 12 | $312,265 | 552,895 | +$6,168 | +1.12c |
| 2026-10 | 21 | $423,082 | 788,755 | +$5,027 | +0.64c |

This is the strongest evidence of a real operating edge: all sampled months are positive, and pair lock plus residual NO dominate. It is still not a lifetime P&L proof because the windows were selected, are not contiguous, exclude unresolved conditions, and do not reconcile to actual wallet cash. The result also changes if the `settled_cache.json` changes; the current hash does not match the input manifest.

## 7. Drawdown and peak cash float

There is no continuous, complete cash ledger, so there is no single provable max drawdown.

- **Expiry-cohort proxy:** latest closed-union curve has max drawdown **−$646.45**. The older snapshot alone gives **−$1,181.85**. This proxy assigns P&L to `endDate`, not to the date cash was received.
- **API-timestamp proxy:** ordering closed rows by `timestamp` gives max drawdown **−$11,891.63**, from 2026-08-26 to 2026-08-28. The worst single day is **−$11,413.14** on 2026-08-27. This timestamp may be the last position update rather than the exact cash event, so it is also a proxy.
- The two proxies differ by more than $11K. That gap is itself evidence that true drawdown is not identifiable from the current data.

Peak cash float from 65 full-day activity windows:

- buys/day median **$18,863**, p90 **$26,645**,
- structural inflow/day median **$19,585**, p90 **$26,321**,
- peak net outflow median **$626**, p90 **$1,698**, maximum **$4,143.40**,
- maximum occurred in `2026-08-17_00Z_24h.jsonl`: buys $26,801.61, inflow $23,751.31, peak outflow $4,143.40.

This is intraday working-capital float, not total account capital and not a return-on-capital measure.

## 8. What the current data can and cannot prove

### Can prove

- The API snapshots contain a positive closed `realizedPnl` aggregate and a large negative open tail.
- After removing known closed/open overlaps, the best available mark-to-market range is approximately **+$31.7K to +$33.6K**.
- The target had a positive operating reconstruction in every sampled month, driven mainly by pair lock and residual NO.
- Clean single-leg NO 0.80–0.95 has a positive strict-settlement counterfactual in every month and a meaningful unit edge.
- Whole-book P&L is highly condition-concentrated and fails monthly top-1% removal in August–October.

### Cannot prove

- That **+$38K** is a correct wallet-level result. The current non-double-counted range tops out at +$33.6K.
- That the reported P&L is net of all fees. Closed rows have no fee field; open entry fees are only partially observable.
- That open positions were settled at the last recorded marks. The complete open snapshot is stale; the fresh one is incomplete.
- That `realizedPnl` equals cash received, cash in the wallet, or cash available after withdrawals/deposits.
- A true daily cash equity curve, true max drawdown, or true peak capital requirement.
- That the six-month result is durable. It is tail-dependent at the condition level and the activity sample is not a full lifetime tape.

## 9. Minimum dataset/accounting needed for a durable claim

To upgrade this from "plausible positive economic P&L" to "durable economic profit", the minimum evidence set is:

1. **Complete event-level cash ledger for the full wallet life**: every BUY, SELL, MERGE, CONVERSION, REDEEM, fee, maker rebate, taker rebate, reward, deposit, and withdrawal, with transaction hash and timestamp.
2. **Reconciliation to balances**: starting and ending USDC plus token inventory, with cost basis and realized/unrealized split reconciled to the ledger. The reconciliation should match the API aggregate within a stated tolerance and explain every residual.
3. **Complete resolution data** for every condition, including exact 0/1 outcomes and an explicit unresolved bucket. No silent exclusion of unsettled conditions from headline P&L.
4. **A continuous daily P&L history**, not selected 24h windows, covering at least six consecutive months and preferably a forward period. The same conclusion must hold after removing the top 1% of conditions/events each month.
5. **An independent concentration and drawdown report** using the actual cash curve: monthly P&L, top-1%/top-5% condition removal, top-event share, worst day, max drawdown, and peak working capital.
6. **Separate fee/reward accounting** so the profit can be evaluated both gross and net, and so rebates cannot be mistaken for spread or settlement edge.

For a durable verdict, the six-month closed/open evidence should show positive net P&L **after** top-1% removal and should be confirmed on an independent forward period. The current data does not meet that standard.

## 10. Exact reproduction commands

Primary input hashes and counts:

```bash
shasum -a 256 \
  data/target_closed.jsonl \
  data/target_closed_2026-10-28.jsonl \
  data/target_open.jsonl \
  data/settled_cache.json
wc -l \
  data/target_closed.jsonl \
  data/target_closed_2026-10-28.jsonl \
  data/target_open.jsonl
find data/activity_windows -maxdepth 1 -type f -name '*.jsonl' | sort \
  | xargs shasum -a 256 | shasum -a 256
```

Existing scripts:

```bash
python3 scripts/target_longterm_persistence.py
PYTHONPATH=scripts python3 scripts/target_longterm_structure.py
python3 scripts/target_capital_cycle.py
python3 scripts/target_activity_econ.py --glob 'data/activity_windows/*_24h.jsonl'
python3 scripts/target_longterm_risk.py \
  --closed data/target_closed_2026-10-28.jsonl \
  --open data/target_open.jsonl \
  --lo 0.80 --hi 0.95 --basis settlement \
  --sims 10000 --daily-shares 4510
```

The existing scripts use the older closed file where hardcoded. The union, monthly concentration, overlap reconciliation, and drawdown numbers in this report were computed with the following read-only script:

```bash
python3 - <<'PY'
import collections, datetime, json, math

def load(path):
    return [json.loads(line) for line in open(path)]

old = {r['asset']: r for r in load('data/target_closed.jsonl')}
fresh = {r['asset']: r for r in load('data/target_closed_2026-10-28.jsonl')}
closed = dict(old)
closed.update(fresh)
opened = {r['asset']: r for r in load('data/target_open.jsonl')}

closed_realized = sum(float(r.get('realizedPnl') or 0) for r in closed.values())
open_remainder = [r for a, r in opened.items() if a not in closed]
open_total = sum(float(r.get('realizedPnl') or 0) + float(r.get('cashPnl') or 0)
                 for r in open_remainder)
print('closed_union_rows', len(closed))
print('closed_union_realized', round(closed_realized, 2))
print('open_remainder_rows', len(open_remainder))
print('open_remainder_total', round(open_total, 2))
print('reconciled_total', round(closed_realized + open_total, 2))

conditions = collections.defaultdict(lambda: {
    'closed': 0.0, 'all': 0.0, 'end': '?', 'yes': False, 'no': False})
for r in closed.values():
    c = conditions[r['conditionId']]
    v = float(r.get('realizedPnl') or 0)
    c['closed'] += v
    c['all'] += v
    end = (r.get('endDate') or '')[:10]
    c['end'] = end if c['end'] == '?' else max(c['end'], end)
    c[(r.get('outcome') or '').lower()] = True
for r in open_remainder:
    c = conditions[r['conditionId']]
    v = float(r.get('realizedPnl') or 0) + float(r.get('cashPnl') or 0)
    c['all'] += v
    end = (r.get('endDate') or '')[:10]
    c['end'] = end if c['end'] == '?' else max(c['end'], end)
    c[(r.get('outcome') or '').lower()] = True

rows = [r for r in conditions.values()
        if '2026-05' <= r['end'][:7] <= '2026-10']
for month in sorted({r['end'][:7] for r in rows}):
    rs = [r for r in rows if r['end'][:7] == month]
    print(month, len(rs), round(sum(r['closed'] for r in rs), 2),
          round(sum(r['all'] for r in rs), 2))

for key in ('closed', 'all'):
    total = sum(r[key] for r in rows)
    for frac in (0.01, 0.05):
        removed = 0.0
        count = 0
        for month in sorted({r['end'][:7] for r in rows}):
            rs = [r for r in rows if r['end'][:7] == month]
            k = max(1, math.ceil(len(rs) * frac))
            removed += sum(sorted((r[key] for r in rs), reverse=True)[:k])
            count += k
        print('concentration', key, frac, count,
              round(removed, 2), round(total - removed, 2))
PY
```

For the timestamp-ordered drawdown proxy:

```bash
python3 - <<'PY'
import collections, datetime, json
rows = {}
for path in ('data/target_closed.jsonl', 'data/target_closed_2026-10-28.jsonl'):
    for line in open(path):
        r = json.loads(line)
        rows[r['asset']] = r
by_day = collections.defaultdict(float)
for r in rows.values():
    d = datetime.datetime.fromtimestamp(
        int(r['timestamp']), datetime.timezone.utc).date().isoformat()
    by_day[d] += float(r.get('realizedPnl') or 0)
cum = peak = mdd = 0.0
for d in sorted(by_day):
    cum += by_day[d]
    peak = max(peak, cum)
    mdd = min(mdd, cum - peak)
print('timestamp_max_drawdown', round(mdd, 2))
PY
```

## 11. Bottom line

- **+$32K to +$34K** is a credible **mark-to-market / API-accounted** result after correcting the obvious snapshot overlap.
- **+$38K** is not supported by the current non-double-counted snapshots.
- The repeatable core is narrow: clean NO 0.80–0.95 contributes about **+$8.2K** of strict settlement counterfactual P&L and **+$2.4K** of target realized P&L; the sampled activity reconstruction contributes **+$19.3K** but is not a full ledger.
- The whole-book result is **not durable under concentration stress**: top-1% removal turns six-month all-mark P&L to **−$21.8K**.
- The minimum missing evidence is a complete, reconciled cash ledger with fees/rewards and complete settlement/open data; until then, the correct verdict is **positive but provisional, tail-dependent, and not proven durable**.
