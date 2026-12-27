# Can the first job be more useful?

This is a development experiment. The release still uses the frozen matcher.
Its risk limits and recorded results do not carry over to a new ranking.

## Plan before judging

- Use only original people whose split is `dev`. Order them by a seeded hash.
  Use the first twenty for development. Reserve the other twenty for one
  comparison after the candidate and predictions have been committed.
  Neither the calibration panel nor the evaluation panel takes part.
- Refit the original logistic model on the development half using the same
  code labels, training sampler, feature list and regularization. Do not load
  the released weights, which already saw everyone in this experiment.
- For development, collect up to fifteen pairs per person from the union
  of three rankings. They use the baseline, skill evidence and lexical
  similarity. Draw the first job of each morning first, cycling through
  the rankings. Deduplicate. Check alternatives on the observed pool
  by holding out whole people. The pool is selective. These are diagnostics.
- Use one person per pack and the existing locked grading task. Grade each
  pair once. Retry only invalid answers. Keep an explicit contradiction of
  a sealed limit bad under the original full-label definition. A missing or
  uncertain grade counts as bad. Never replace an unavailable posting.
- Compare only two rankings on the reserved people. Grade every distinct
  eligible pair in either five-day slate. Pool and shuffle pairs by person
  before grading, hiding rank and method. No human grades. Keep within the
  original cap of 4,000 distinct questions including the main plan.
- Keep the base checks, posting pool, repeat window, company limit,
  number of slots and tie convention. Test the ranking before the gate.
  Neither method can gain by abstaining. No new lambda is fitted or used.

## What counts as an improvement

The primary measure is good first choices per available person-morning,
including empty mornings as zero. Compare all three slots as a secondary
measure. Count bad choices, missing labels, empty mornings and mandatory
rule violations too. Use the same people in both methods. Resample paired
person-weeks for a 95% interval. A positive point estimate with an interval
crossing zero is inconclusive. Report ties and losses. Do not choose a
different candidate after reading the reserved grades.

This measures ranking on synthetic preferences for one reconstructed week.
The person-level interval does not cover new employers, days, or judge error.
It cannot establish how humans would respond or what a new send threshold
would deliver. Keep every release miss in the original results.
