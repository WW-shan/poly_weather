# Source Notes and Search Log

## Search method

- Date: 2026-11-01 Asia/Shanghai.
- API: `https://export.arxiv.org/api/query`.
- Queries: prediction market; market making + inventory; adverse selection + limit order; prediction market + arbitrage; weather + prediction market; Polymarket; favorite-longshot + prediction; complete set + market; inventory risk + market making.
- Raw XML: `arxiv_*.xml`.
- Unique records retrieved: 94.
- Selected for synthesis: 17.
- Evidence level: abstract-level review. Full papers were not downloaded or reproduced.

## Selection criteria

A source was selected only if it directly constrained at least one of:

- state-dependent market making under inventory and settlement risk;
- executable pair/complete-set arbitrage and capital lock-up;
- prediction-market weather calibration or favorite-longshot bias;
- backtest realism: fill probability, adverse selection, latency, fees, settlement;
- Polymarket microstructure data quality;
- event finality/redemption accounting.

## Important limitations

1. Several selected papers are very recent (2026) and may not yet be peer-reviewed. Treat them as research input, not settled fact.
2. The review uses abstracts, not full methods/results. Exact effect sizes and assumptions must be checked before implementation.
3. The papers study different venues, markets, periods, and data quality. None directly proves the target wallet's objective or copyability.
4. The external literature cannot replace local event-level evidence, forward paper testing, or account-confirmed fills.
5. The search is not a systematic review. It is a targeted constraint-gathering exercise.

## How to use these sources

- Use theory to define state variables and risk terms.
- Use empirical weather-market papers to challenge the assumption that a public weather model has alpha.
- Use executable-arbitrage papers to distinguish pair lock from risk-free arbitrage.
- Use microstructure/backtest papers to set minimum realism requirements.
- Never cite an abstract as proof that our strategy will work.
