# 0004. One risk unit, by morning

## The usual approach

Report precision: of the jobs sent, how many were good. Often a second measure sets the threshold and
a third appears on the page.

## What was chosen

One unit throughout: the share of a person's five mornings with at least one bad job sent. The gate
chooses λ on it, with α = 0.10, from 80 calibration people. The same quantity is to be measured on 120
others, and the page words it as "No more than 1 morning in 10 should contain a bad job."

The risk behind it is a logistic regression in `risk.py`, trained only on the 40 dev people. It may use
eleven features: `exp_shortfall_years`, `exp_over_years`, `n_unknown`, `unknown_pay`,
`unknown_work_mode`, `unknown_experience`, `skill_overlap`, `bm25_percentile`,
`family_is_first_choice`, `posting_age_days` and `readers_disagree`. A test fails if the code has a
feature that is neither in ARCHITECTURE section 7 nor added by a line in a decision record.

## Why

A person meets a morning, not a ratio over all users. Precision can also look good while a few people
get most of the bad jobs. The morning share gives each person equal weight, stays between 0 and 1, and
only rises as λ loosens, which conformal risk control needs. Using one unit for the choice, the test
and the wording means that the promise and the measurement cannot drift apart.

## Where it still fails

- **Three bad jobs in one morning count as one.** The bad share of jobs sent is a different number, and
  the spec requires it beside the risk in type at least as large.
- **It is an average.** It promises nothing for one person or a subgroup. A correct procedure still lands
  above 10% on some panels: see `panels_with_bad_morning_rate_above_alpha` in `reports/sim.json`.
- **It covers new people from the same generator only,** on the same postings and mornings. New days, new
  postings and real users are outside it.
- **Sending nothing scores perfectly.** Coverage must be read with it. Below 15%, the result is worded as
  "Not a meaningful test".
- **"Bad" depends on who labels.** Code labels share an idea of fit with the matcher. They also ignore
  required skills that no synthetic card can hold, which reads the plan more narrowly than its words
  (build log, M6, amendment 11). Model grades can be wrong too. No human label exists yet.
- **Closed jobs are not counted,** because rebuilt mornings hold only jobs still open at capture.
