# Runbook

所有命令只读公开数据，不需要私钥，不会签名或下单。默认使用
`PM_PROXY=socks5h://127.0.0.1:10808`，可用环境变量覆盖。

## 1. 采集钱包活动

```bash
python3 scripts/collect_wallet_activity.py \
  --user 0x6011655c4afb76f36dd1b08a137a1ba73466b31e \
  --start 2026-03-01T00:00:00Z \
  --end 2026-11-19T23:30:00Z \
  --out data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl \
  --receipt data/research/wallet_hightemptation_2026-11-19/raw/activity.receipt.json
```

## 2. 采集 CLOB winner 元数据

```bash
python3 scripts/collect_clob_markets.py \
  --activity data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl \
  --out data/research/wallet_hightemptation_2026-11-19/raw/markets.jsonl \
  --receipt data/research/wallet_hightemptation_2026-11-19/raw/markets.receipt.json \
  --workers 24
```

## 3. 采集 Gamma closedTime

```bash
python3 - <<'PY'
import json
rows = map(json.loads, open('data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl'))
conds = sorted({r['conditionId'] for r in rows if r.get('type') == 'TRADE'})
json.dump({'conditions': conds}, open('data/research/wallet_hightemptation_2026-11-19/raw/conditions.json', 'w'), indent=1)
PY
python3 scripts/fetch_resolution_times.py \
  --conditions-file data/research/wallet_hightemptation_2026-11-19/raw/conditions.json \
  --out data/research/wallet_hightemptation_2026-11-19/raw/resolution_times.json \
  --workers 8 --settled-cache ''
```

## 4. 目标自身经济与价格带

```bash
python3 scripts/analyze_wallet_activity.py \
  --activity data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl \
  --markets data/research/wallet_hightemptation_2026-11-19/raw/markets.jsonl \
  --resolution-times data/research/wallet_hightemptation_2026-11-19/raw/resolution_times.json \
  --output data/research/wallet_hightemptation_2026-11-19/analysis/ANALYSIS.json
```

## 5. 本地即时回测：目标价填单上界

```bash
python3 scripts/replay_wallet_copy.py \
  --activity data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl \
  --markets data/research/wallet_hightemptation_2026-11-19/raw/markets.jsonl \
  --output-dir data/research/wallet_hightemptation_2026-11-19/replay/base \
  --strategy follow --strategy hold \
  --delays 0 --slippages 0 .001 .005 .01 .02
```

只测 `No <=0.95`：

```bash
python3 scripts/replay_wallet_copy.py \
  --activity data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl \
  --markets data/research/wallet_hightemptation_2026-11-19/raw/markets.jsonl \
  --output-dir data/research/wallet_hightemptation_2026-11-19/replay/no_follow_le95 \
  --strategy follow --delays 0 \
  --slippages 0 .001 .005 .01 .02 \
  --outcome no --max-entry-price .95
```

## 6. 公开成交窗口执行回放

```bash
python3 scripts/collect_public_trade_windows.py \
  --activity data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl \
  --out data/research/wallet_hightemptation_2026-11-19/raw/public_prints_no_le95_w300.jsonl \
  --receipt data/research/wallet_hightemptation_2026-11-19/raw/public_prints_no_le95_w300.receipt.json \
  --outcome no --max-entry-price .95 --max-wait 300 --workers 24

python3 scripts/replay_wallet_public_tape.py \
  --activity data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl \
  --prints data/research/wallet_hightemptation_2026-11-19/raw/public_prints_no_le95_w300.jsonl \
  --markets data/research/wallet_hightemptation_2026-11-19/raw/markets.jsonl \
  --output-dir data/research/wallet_hightemptation_2026-11-19/public_tape/no_le95_grid \
  --strategy follow --strategy hold \
  --entry-delays 0 5 15 30 --exit-delays 0 \
  --slippages 0 .005 .01 .02 \
  --participations .1 .25 1 \
  --max-wait 300 --outcome no --max-entry-price .95
```

## 7. 验证

```bash
python3 -m pytest -q \
  scripts/test_collect_wallet_activity.py \
  scripts/test_collect_clob_markets.py \
  scripts/test_collect_public_trade_windows.py \
  scripts/test_replay_wallet_copy.py \
  scripts/test_replay_wallet_public_tape.py \
  scripts/test_analyze_wallet_activity.py
```
