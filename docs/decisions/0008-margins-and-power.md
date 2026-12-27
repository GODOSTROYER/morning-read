# 0008. Margins and power

## The usual approach

Test for a difference and ship if none is significant. With few people that passes almost anything,
because weak evidence of harm is read as no harm.

## What was chosen

Harm and safety are separate questions. Effects are per person-week, new policy minus old.

- **BLOCK** needs evidence of harm: a rule break, a 95% interval that shows more bad or fewer good jobs, or
  clearly more people with three empty mornings in a row.
- **SHIP** needs evidence that harm is small: at most **+0.25** bad jobs and at least **−0.50** good jobs, each
  at a one-sided 95% bound, with limits on empty streaks and bad mornings.
- Anything else is **NOT ENOUGH EVIDENCE**.

The interval is the wider of two bootstraps: people alone, and people with companies. The rule is in
`evals/verdict_rule.yaml`.

## Why

The margins are judgements, fixed before any result. In plain terms, they allow one extra bad job per
person in four weeks, or one good job lost in two. A bad job is thus given twice the weight of a lost
good one. No user data stands behind these values.

The simulation asks how often the complete check is wrong when the truth is known. In
`reports/sim.json`, `block` for the `harmless` cases should be at most 7%. `ship` for the two cases
with harm exactly at a margin should be at most 5%. `not_enough` is the price of caution. The plan
allowed one remedy if false BLOCK was too high: tighten the harm tests from 2.5% to 1%. It was not
needed and not used.

## Where it still fails

- **Low power for larger changes.** The more jobs a harmless change swaps, the less often it gets SHIP.
  Read `ship` across the harmless cases.
- **The rates rest on assumed variances,** printed under `assumptions`. A rerun with variances measured on
  dev and calibration people belongs in `reports/power.json`, which did not exist when this was written.
- **The wider interval is very cautious.** It covers the truth more often than its nominal 95%, which costs
  power. `bootstrap_a_alone_ship` shows what people alone would give.
- **The simulation does not test everything.** It has no rule breaks and no missing labels.
- **Margins add up.** Several releases could each use the full allowance. Compare each one with the
  original `base` too.
- **An absolute margin can be a large share of a small number.** The report must print both margins as a
  percentage of what `base` sends.
- **SHIP never means "no harm".** It means that harm, if any, is within the margin on this synthetic panel.
