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

## How to choose a challenger

Keep the original logistic recipe as the comparator. During fitting,
use five fixed folds of four people each. Within each fold, fit only
on the other sixteen people. Rank each person's observed pool by its
last-morning features. This diagnostic does not replay exposure over
the week. The sampling pool was drawn partly with the code estimator
on the full fitting half, so do not use these diagnostics as final evidence.

Prefer higher mean binary nDCG at five jobs. This gives more credit for
a useful job near the top. A person with no positives gets zero. Break
ties by the fraction of good versus bad pairs correctly ordered, averaged
over people with both, then by method name. Advance the best alternative
even if the baseline leads. Keep the result whichever way it falls.

Compare three simple rankings, by search match, smoothed Dice overlap
and cosine overlap with rarity weights and skill names in the title.
Also compare two objectives on each skill representation, including
the original representation. One predicts the bad label of each pair.
The other learns which job would be preferred within the same person.
It trains on differences between every good and every bad job for that
person in both directions. It has no interpretation as an absolute
probability. All trained alternatives use the original logistic solver
and feature list. Their order, never their numerical risk, goes to the
allocator. No model sees a name, protected trait, card or grade at
ranking time.

## Reproduce the comparison

From a clone with the locked dependencies installed use

```sh
uv run --offline python -m evals.dev_study select
uv run --offline python -m evals.dev_study report
```

The first command refits the alternatives with the recorded fitting
judgements. The second checks the predictions against the committed
lock before joining the reserved grades. It writes the study's own
`reports/report.json` here. No raw text, API key or network is needed.
The original study used `lock`, a signed commit, then `prepare` to
draw the questions. Neither operation is part of replay.

The lock covers the code, protocol, inputs, fitting records and both
ordered slates. On the recording machine the public rows must also
match the private plan and imported answers. On a clean clone the
source of the numeric grades is the committed record. It contains
request hashes and recorder IDs but no quotes. An answer still
awaiting import blocks the report. An exhausted retry, an unavailable
text and an uncertain answer count against the filled slot.

For error analysis report the numbers of mornings gained and lost,
explicit contradictions with the sealed limits, checks marked unknown,
and agreement between code and numeric judgements on the same questions.
A missing field can be flagged without failing a check. The guard tests
what the system knew. A sealed contradiction tests the independent label.
Search frequencies and skill weights use a single reconstructed corpus,
including jobs only available later in that week. The original exposure
rules still restrict the openings available on each morning.
