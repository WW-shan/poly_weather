# Stage U — Forward Execution Delay Sensitivity

- **Status:** `EXPLORATORY_EXECUTION_SENSITIVITY`; production **NO-GO**.
- **Reproducer:** `scripts/target_forward_delay_sensitivity.py`
- **Tests:** `scripts/test_target_forward_delay_sensitivity.py` (**9 passed**)
- **Artifact:** `stage_u_forward_delay_sensitivity_2026-11-05T0910Z/`
- **Source signals:** `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T0830Z/`
- **Source signals SHA-256:**
  `c9343203106f7c6f6445bec36ca5ec30bfc698b51740f93a3cc4aac6e0ee6e24`

## Question

Does the frozen Stage-T forward signal set become economically viable when
execution starts at 5s, 15s, 30s, or 60s after the target fill?

Only the execution delay and the resulting causal book changed. The signal
selection, side, price, size, displayed-depth sharing, 1c adverse-slippage
cap, select-only inventory, and settlement map were held constant.

## Data boundary

- selected signals: **244**
- selected conditions: **83**
- conditions filled at the frozen 30s baseline: **39**
- verified filled conditions: **13 / 39** (**33.33%**)
- settlement cache SHA-256 at run:
  `426ca118b337701c0b1424d71faf854d57eed6a98202e9587cb677d0a7c3904d`
- effective outcome SHA-256:
  `4cbedee7300511cf8c0b72f9160e3b6ddb0b40e98cb6b024aa36cbf33738b7d9`

The 30s baseline reproduced the frozen Stage-T result exactly: **82 fills**,
**$55.433826564** buy cost, **-$39.433826564** net worst, and **39**
settlement conditions.

## Results

| delay | requests | causal books | fills | fill/book | net fee=0 | unit fee=0 | net fee=.005 | coverage | verdict |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 5s | 244 | 228 | 86 | 37.7% | -$43.74 | -4.19c | -$48.97 | 31.8% | DATA_BLOCKED |
| 15s | 244 | 228 | 82 | 36.0% | -$40.26 | -3.87c | -$45.46 | 30.0% | DATA_BLOCKED |
| **30s** | 244 | 227 | 82 | 36.1% | **-$39.43** | **-3.78c** | **-$44.65** | 33.3% | DATA_BLOCKED |
| 60s | 244 | 225 | 80 | 35.6% | -$45.13 | -4.55c | -$50.09 | 32.4% | DATA_BLOCKED |

The 30s delay is the least-negative forward delay, but it is still negative
and remains blocked by the existing settlement-coverage and fill-count rules.
Faster execution adds fills but also adds losing cost: 5s has 86 fills and
**-$43.74** net worst, worse than 30s.

## Historical comparison

The same branch and execution protocol were already tested historically:

| delay | historical fills | historical net | historical unit | forward fills | forward net | forward unit |
|---:|---:|---:|---:|---:|---:|---:|
| 5s | 427 | +$334.38 | +5.87c | 86 | -$43.74 | -4.19c |
| 15s | 403 | +$328.68 | +6.17c | 82 | -$40.26 | -3.87c |
| 30s | 398 | +$305.35 | +5.79c | 82 | -$39.43 | -3.78c |
| 60s | 388 | +$279.48 | +5.27c | 80 | -$45.13 | -4.55c |

Historical 5s/15s were positive but below the existing 95% coverage gate;
historical 30s was the only delay that passed it and had a CI above zero.
Forward, every delay is negative. The difference is a **selection-shift /
sample-period problem**, not an execution-delay problem.

## Execution diagnostics

Forward 30s:

- book coverage: **93.03%** (227/244)
- missing causal book: **17**
- slippage-blocked: **128**
- candidate after 1c cap: **99**
- fills: **82**
- fill rate given book: **36.12%**
- book wait p50/p90/max: **74.0s / 131.4s / 172.0s**
- signal-to-fill p50/p90/max: **105.5s / 162.5s / 183.0s**
- fill price minus signal p50/p90/max: **+0.60c / +1.00c / +1.00c**

The median book wait is about **74 seconds**, so the recorded tape does not
support treating the 30s delay as an instantaneous fill. The model waits for
the first causal book and then shares displayed depth across requests.

## Data-accuracy audit

`EXECUTION_AUDIT.json` passes all checks:

- source signal hash and count match the frozen source result;
- all 244 requests preserved at every delay;
- signal identity preserved at every delay;
- every `exec_ts` equals `signal_ts + delay`;
- every attached book timestamp is causal;
- book waits stay within 300s;
- select-only inventory, no MERGE/CONVERSION;
- fills reconcile across fee stresses;
- book coverage reconciles to request counts;
- 30s baseline reproduces source requests/fills/conditions.

No outcome field is used to select or filter signals.

## Decision

Do **not** promote 5s, 15s, or 30s. The forward sample remains
**DATA_BLOCKED** at **13/39 coverage** and **82 fills**. Execution delay does
not rescue the forward selection shift. Wait for verified settlements and
test a genuinely new behavioral question; do not add a price/concentration
gate to make this sample look better.

Production remains **NO-GO / no real money / no leverage**.
