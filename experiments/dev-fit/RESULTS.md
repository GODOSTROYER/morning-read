# Did the first choice improve?

**Inconclusive.** The original training recipe put a useful job first on **48 of 100 mornings**. The challenger did so on **50 of 100**. The paired change was **+2.0 pp [-5.0, +10.0]**.

**Missing evidence matters.** The original had 7 uncertain or missing first grades and the challenger had 4. The signed rule counts them as bad. In a sensitivity scenario where they all turned out useful, first choices would be 55/100 versus 54/100 (−1.0 pp). Sealed contradictions still count as bad.

Both methods used the same 20 reserved synthetic profiles, five reconstructed mornings and the same base checks. They can select different jobs as well as change their order before the send decision. A useful first job passes the sealed limits and earns a model grade of 2 or 3. An empty first slot earns no credit.

**Practical choice.** Keep the release unchanged. The separate [order-only experiment](#did-reordering-help-on-different-jobs) is worth trying on new people. It cannot improve the number or quality of jobs sent by itself. The release uses a risk gate and shuffles the jobs shown. Neither study measures the order a visitor sees.

The challenger gained 13 mornings and lost 11. Across whole weeks, 5 people gained, 5 lost and 10 tied. The methods placed the same job first on 23 mornings. Both had no choice on 15.

## What changed in the rankings

| Measure | Original recipe | Challenger | Paired change and 95% interval |
|---|---:|---:|---:|
| Useful first choices | 48/100 | 50/100 | +2.0 pp [-5.0, +10.0] |
| Useful jobs in all slots | 126/300 | 124/300 | -0.7 pp [-2.0, +0.7] |
| Bad jobs in all slots | 101/300 | 104/300 | +1.0 pp [-0.3, +2.3] |
| Mornings with any bad job | 62/100 | 59/100 | -3.0 pp [-9.0, +3.0] |
| Useful first choices by code alone | 61/100 | 57/100 | -4.0 pp [-13.0, +5.0] |
| Useful jobs by code alone | 159/300 | 155/300 | -1.3 pp [-4.7, +2.0] |

Changes are challenger minus original recipe in percentage points (pp). Intervals resample paired person-weeks. They describe uncertainty over profiles, with the same postings, days and judges. Only the first row is primary.

## Where a different order could help

| Whole morning | Useful first | Useful only later | Jobs but none useful | Empty |
|---|---:|---:|---:|---:|
| Original recipe | 48 | 19 | 18 | 15 |
| Challenger | 50 | 13 | 22 | 15 |

The original offered at least one useful job on 67 mornings. The challenger did so on 63. Only mornings with a useful job lower down could gain from reordering alone. Empty mornings and slates with no useful job require a change to which jobs are available or selected.

| Checks on filled slots | System violations | Sealed contradictions | Uncertain or missing grades | Unknown checks |
|---|---:|---:|---:|---:|
| Original recipe | 0 | 7 | 11 | 326 |
| Challenger | 0 | 6 | 10 | 348 |

The guard checks the facts available to the system. The sealed limits are independent. One job can have multiple unknown checks. The policy allows some unknowns with a warning.

## Why the training target matters

The release filled 9.4% of available places. Its model-judged bad-morning rate was 8.7%, while 38.2% of the jobs it sent were bad. An empty morning cannot contain a bad job. These measures have different denominators.

The original model learns to predict a rule-based label. The judge weighs the person's words against the complete posting. The table compares those two answers for the same jobs, excluding automatic contradictions, missing grades and uncertain answers.

| Source | Agree | Only code says useful | Only judge says useful |
|---|---:|---:|---:|
| Published base slates | 720/1379 (52.2%) | 490 | 169 |
| Fitting pool | 115/251 (45.8%) | 92 | 44 |
| Reserved union | 157/262 (59.9%) | 66 | 39 |

Disagreement alone cannot establish which label is closer to a person's preference. The published comparison used mixed recorders. The development study used only Astra High.

## Candidate selection

The selected ranking was `paired_specific`. The original recipe was refitted on the 20 fitting profiles. Five folds held out whole people. Normalized discounted gain at five (nDCG@5) rewards useful jobs higher in the ranking. Concordance is the fraction of useful versus bad pairs ordered correctly, with half credit for ties. The observed pool favors the methods that supplied the questions. It uses last-day features.

| Method | nDCG@5 | Concordance |
|---|---:|---:|
| `paired_specific` | 0.559 | 0.651 |
| `specific` | 0.554 | 0.613 |
| `paired_original` | 0.551 | 0.641 |
| `logistic_dice` | 0.531 | 0.662 |
| `logistic_specific` | 0.529 | 0.666 |
| `paired_dice` | 0.527 | 0.633 |
| `logistic_original` | 0.527 | 0.659 |
| `skills` | 0.518 | 0.594 |
| `lexical` | 0.475 | 0.644 |
| `baseline` | 0.471 | 0.576 |

**Separate fitting-only check.** Keeping the same jobs and combining search and skill ranks changed 22 first choices in 100 mornings. The possible change in useful first choices was +7 to +9. This range covers 2 switches with incomplete grades. It measures missing information, not sampling uncertainty. This alternative was never tried on the reserved people.

## Did reordering help on different jobs?

**More useful first choices on this development sample.** The same 20 fitting profiles faced different jobs. We removed every job previously drawn for that person. The original ranking was trained on the other folds. Within each list, combining search and skill ranks preserved every job and empty place. No reserved profiles entered this follow-up.

Useful first choices went from **27/100** to **34/100** (+7.0 pp [+2.0, +13.0]). Both had 25 empty mornings. Of the 22 mornings with a different first job, 9 gained a useful job and 2 lost one. Over the week, 5 people gained, 0 lost and 15 tied.

**Small-sample check.** Only 5 profiles had a nonzero weekly change. An exploratory two-sided sign test on those profiles gives p = 0.0625, assuming independent and equally likely gains and losses. It ignores the size of each change. The paired bootstrap can only resample the weeks observed here. A fresh set of profiles is needed to test generalization.

The draw included 97 distinct pairs. 92 received numeric grades. Sealed contradictions numbered 4, unavailable texts 1, uncertain answers 0 and exhausted retries 0. Unresolved grades affected 1 switch. Resolving them either way allows a net change of +7 to +8 useful first choices. This range covers missing answers only. We did not pool this follow-up with the main comparison.

[New-pair plan](NEW_PAIRS.md) · [Signed predictions](extra-lock.json) · [Follow-up report](extra/reports/report.json)

## Recording coverage for the main comparison

| Pool | Distinct pairs | Judged numerically | Sealed contradictions | Unavailable text | Cannot tell | Exhausted retries |
|---|---:|---:|---:|---:|---:|---:|
| Fitting | 267 | 251 | 10 | 5 | 1 | 0 |
| Reserved | 281 | 262 | 7 | 11 | 1 | 0 |

The union counts a pair once. Both rankings receive the same answer for any shared pair. Non-numeric outcomes count against any filled slot. No human labelled the comparisons. The original evaluation, risk calibration, send policy and [release results](../../docs/RESULTS.md) remain unchanged.

[Study design](README.md) · [Order-only plan](HEADROOM.md) · [Ranking lock](lock.json) · [Study report](reports/report.json) · [Order analysis](headroom/reports/report.json)

## Try the ordering on invented jobs

Run `uv run --offline python -m evals.dev_preview` to see the original and proposed positions, the search rank and the skill rank. Lower sums go first, with the original order breaking ties. The [implementation](../../evals/dev_preview.py) returns new opening indices without changing the slate or reassigning its risk scores.

Rebuild the reports from the repository root with the installed dependencies.

```sh
uv run --offline python -m evals.dev_study report
uv run --offline python -m evals.dev_headroom
uv run --offline python -m evals.dev_extra report
uv run --offline python -m evals.dev_results
```
