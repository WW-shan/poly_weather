# Target Bucket-Selection Match

> Descriptive behavior analysis only. No settlement outcome, PnL, or trading rule is read.

- generated UTC: `2026-11-04T08:06:43.153324+00:00`
- target events analyzed: **82**
- mean decision-time book coverage: **72.1%**
- target selected set contiguous: **87.8%**

## Candidate-rule match

| candidate | events | exact match | mean IoU | target overlap |
|---|---:|---:|---:|---:|
| Top-k contiguous by YES mid | 68 | 63.2% | 0.833 | 88.3% |
| Window centered on max YES mid | 59 | 54.2% | 0.784 | 84.9% |
| Top-5 contiguous by YES mid | 63 | 17.5% | 0.737 | 92.7% |
| Smallest window covering 50% YES mass | 14 | 7.1% | 0.375 | 37.9% |
| Smallest window covering 90% YES mass | 14 | 21.4% | 0.725 | 78.3% |
| Smallest window covering 95% YES mass | 14 | 21.4% | 0.804 | 94.3% |
| Smallest window covering 97% YES mass | 14 | 28.6% | 0.773 | 99.0% |
| Smallest window covering 99% YES mass | 14 | 0.0% | 0.594 | 100.0% |
| Smallest k in 4-6 covering 95% YES mass | 74 | 27.0% | 0.772 | 87.1% |
| Smallest k in 4-6 covering 97% YES mass | 74 | 24.3% | 0.749 | 89.1% |
| Smallest k in 3-7 covering 95% YES mass | 76 | 23.7% | 0.745 | 82.6% |

## By target range size

| target buckets | events | top-k events | exact match | mean IoU |
|---:|---:|---:|---:|---:|
| 2 | 7 | 7 | 42.9% | 0.619 |
| 3 | 16 | 16 | 68.8% | 0.794 |
| 4 | 23 | 22 | 81.8% | 0.927 |
| 5 | 23 | 17 | 64.7% | 0.882 |
| 6 | 8 | 3 | 0.0% | 0.714 |
| 7 | 3 | 3 | 0.0% | 0.685 |
| 8 | 1 | 0 | — | — |
| 9 | 1 | 0 | — | — |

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
