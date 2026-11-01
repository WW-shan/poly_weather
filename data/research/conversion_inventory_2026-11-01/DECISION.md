# Decision: Conversion-Aware Research

- **Date:** 2026-11-01
- **Production decision:** **NO-GO**
- **Candidate:** conversion-completed selected-range NO basket
- **Verdict:** **REJECTED**

## Why

The candidate lost money on the frozen 10/22–25 sample:

- net **-$16.11**;
- unit edge **-0.712c/share**;
- event bootstrap 95% CI **[-$32.59, +$1.85]**;
- 0.5c fee **-$32.53**;
- 50% fill **-$19.61**;
- only 1 of 4 dates positive;
- completed baskets had negative pair floor;
- the unselected YES tail paid zero in every completed basket.

The direct-pair control was positive (+$56.50) but its CI crosses zero and its
top-5 event share is 62.2%; it is not promotable either.

## What this establishes

1. NegRisk conversion is a real, decodable protocol primitive.
2. The target uses it to reshape inventory inside the selected bucket set, not
   to harvest a generic unselected YES tail.
3. Copying the conversion shape without copying selected-bucket residual
   selection is not enough.
4. The target panel is descriptively positive (+$1,885.23 cash plus residual
   across 431 events), but our frozen strategy loses. The gap is selection and
   execution, not the existence of conversion.
5. Pair lock remains the more promising base, but it must be paired with
   selected-bucket residual selection, queue evidence, and a causal weather or
   relative-value signal.

## What not to do

- Do not tune conversion index sets, range size, or thresholds on 10/22–25.
- Do not treat conversion cash as alpha.
- Do not promote the direct-pair control from this sample.
- Do not change v4 or lower production gates.

## Next valid work

1. Obtain a pristine, settlement-complete forward sample.
2. Model selected-bucket residual selection explicitly.
3. Add queue/adverse-selection evidence and account-confirmed fills.
4. Only then consider a paper pilot.
