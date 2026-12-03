# Target Bucket-Selection Match

> Descriptive behavior analysis only. No settlement outcome, PnL, or trading rule is read.

- generated UTC: `2026-11-04T07:18:33.054100+00:00`
- target events analyzed: **34**
- mean decision-time book coverage: **82.6%**
- target selected set contiguous: **100.0%**

## Candidate-rule match

| candidate | events | exact match | mean IoU | target overlap |
|---|---:|---:|---:|---:|
| Top-k contiguous by YES mid | 33 | 78.8% | 0.929 | 95.7% |
| Window centered on max YES mid | 27 | 66.7% | 0.881 | 92.7% |
| Top-5 contiguous by YES mid | 33 | 27.3% | 0.830 | 94.1% |
| Smallest window covering 50% YES mass | 5 | 0.0% | 0.347 | 34.7% |

## By target range size

| target buckets | events | top-k events | exact match | mean IoU |
|---:|---:|---:|---:|---:|
| 3 | 1 | 1 | 100.0% | 1.000 |
| 4 | 13 | 13 | 92.3% | 0.969 |
| 5 | 15 | 14 | 64.3% | 0.881 |
| 6 | 4 | 4 | 75.0% | 0.929 |
| 7 | 1 | 1 | 100.0% | 1.000 |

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
