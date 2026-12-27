# Did the first choice improve?

**Inconclusive.** The original training recipe put a useful job first on **48 of 100 mornings**. The challenger did so on **50 of 100**. The paired change was **+2.0 pp [-5.0, +10.0]**.

Both methods used the same 20 reserved synthetic profiles, five reconstructed mornings and the same base checks. This measures the order of jobs before the send decision. A useful first job passes the sealed limits and earns a model grade of 2 or 3. An empty first slot earns no credit.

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

Only the second count is recoverable by changing order alone. Empty mornings and slates with no useful job require a change to which jobs are available or selected.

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

## Recording coverage

| Pool | Distinct pairs | Judged numerically | Sealed contradictions | Unavailable text | Cannot tell | Exhausted retries |
|---|---:|---:|---:|---:|---:|---:|
| Fitting | 267 | 251 | 10 | 5 | 1 | 0 |
| Reserved | 281 | 262 | 7 | 11 | 1 | 0 |

The union counts a pair once. Both rankings receive the same answer for any shared pair. Non-numeric outcomes count against any filled slot. No human labelled the comparisons. The original evaluation, risk calibration, send policy and [release results](../../docs/RESULTS.md) remain unchanged.

[Study design](README.md) · [Order-only plan](HEADROOM.md) · [Ranking lock](lock.json) · [Study report](reports/report.json) · [Order analysis](headroom/reports/report.json)

Rebuild from the repository root with the installed dependencies.

```sh
uv run --offline python -m evals.dev_study report
uv run --offline python -m evals.dev_headroom
uv run --offline python -m evals.dev_results
```
