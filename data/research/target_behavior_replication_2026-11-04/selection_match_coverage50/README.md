# Target Bucket-Selection Match

> Descriptive behavior analysis only. No settlement outcome, PnL, or trading rule is read.

- generated UTC: `2026-11-04T07:38:49.451749+00:00`
- target events analyzed: **97**
- mean decision-time book coverage: **66.4%**
- target selected set contiguous: **99.0%**

## Candidate-rule match

| candidate | events | exact match | mean IoU | target overlap |
|---|---:|---:|---:|---:|
| Top-k contiguous by YES mid | 56 | 69.6% | 0.883 | 92.3% |
| Window centered on max YES mid | 39 | 69.2% | 0.890 | 93.3% |
| Top-5 contiguous by YES mid | 56 | 23.2% | 0.799 | 90.6% |
| Smallest window covering 50% YES mass | 5 | 0.0% | 0.347 | 34.7% |
| Smallest window covering 90% YES mass | 5 | 0.0% | 0.627 | 62.7% |
| Smallest window covering 95% YES mass | 5 | 60.0% | 0.900 | 93.3% |
| Smallest window covering 97% YES mass | 5 | 20.0% | 0.814 | 96.7% |
| Smallest window covering 99% YES mass | 5 | 0.0% | 0.587 | 100.0% |
| Smallest k in 4-6 covering 95% YES mass | 67 | 32.8% | 0.795 | 82.8% |
| Smallest k in 4-6 covering 97% YES mass | 67 | 29.9% | 0.782 | 85.3% |
| Smallest k in 3-7 covering 95% YES mass | 89 | 21.3% | 0.713 | 72.9% |

## By target range size

| target buckets | events | top-k events | exact match | mean IoU |
|---:|---:|---:|---:|---:|
| 3 | 4 | 4 | 75.0% | 0.800 |
| 4 | 24 | 21 | 85.7% | 0.943 |
| 5 | 37 | 23 | 56.5% | 0.837 |
| 6 | 19 | 6 | 66.7% | 0.905 |
| 7 | 10 | 2 | 50.0% | 0.875 |
| 8 | 2 | 0 | — | — |
| 11 | 1 | 0 | — | — |

## Method

- Decision time is the earliest observed target BUY timestamp for each event.
- Only books with timestamp at or before that cutoff are used.
- A book older than the frozen max age is treated as missing.
- Candidate ranges are built from the event metadata index order.
- The target set is the set of conditions with an observed target BUY.
- No future book, settlement winner, or PnL is read.

## Limitations

- The earliest observed BUY is not necessarily the target order-decision time.
- Target BUY fills do not reveal unfilled quotes or cancellations.
- Book coverage is partial and event metadata may omit some markets.
- A match to a market-implied range is behavioral evidence, not proof of intent.
