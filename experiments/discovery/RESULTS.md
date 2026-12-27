# Does the search travel across datasets?

Generated from [report.json](reports/report.json). See the [protocol and sources](README.md) for reproduction and attribution.

A hit means a retrieved duty has the same normalized title as the query, or the same occupation code for O*NET. Some good matches have a different title. Some jobs under the same title are unrelated. No one rated these suggestions.

## What a remote requirement changes

Across 10,000 synthetic postings and 9 distinct title searches, 9 unfiltered lists contained at least one posting without an explicit Yes for remote work (22 of 45 slots).

Filtering before ranking filled 45 slots. Filtering just the first five after ranking filled 23. The earlier check filled more slots for 9 searches, the same for 0 and fewer for 0. It recovered 0 otherwise empty lists. The two guarded lists contained 0 and 0 violations respectively.

This compares a five-slot cutoff without backfill. Remote eligibility alone does not establish a location match or the value of an extra suggestion.

## Can a duty find its title or occupation?

The first sample in each direction includes absent labels and empty results. The second draws from titles present in both sources, before applying the sample cap. It can include queries outside the first sample. Never pool the two.

### Tech → Roles

1,000 queries across 209 labels against 64,925 candidate duties. The candidate set contains the target label for 465 queries.

| Method | Hit at 1 | Hit at 5 | Supported at 5 | Macro at 5 | MRR at 5 | Empty | Wins / losses / ties |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed first five | 0.0% | 0.0% | 0.0% | 0.0% | 0.000 | 0 | 0 / 48 / 952 |
| BM25 | 0.7% | 4.8% | 10.3% | 2.6% | 0.022 | 0 | 0 / 0 / 1000 |
| Local word vectors | 2.1% | 5.6% | 12.0% | 2.3% | 0.035 | 0 | 37 / 29 / 934 |
| Rank fusion | 1.3% | 5.6% | 12.0% | 2.8% | 0.028 | 0 | 26 / 18 / 956 |

After excluding queries with any remaining title words, 138 of 297 labels are available. Hit at five on this subset is 0.0% for Fixed first five, 2.4% for BM25, 2.0% for Local word vectors, 2.4% for Rank fusion.

Leaving out each label in turn, the difference in hit rate at five between rank fusion and BM25 ranges from +0.41 to +1.12 percentage points.

### Tech → Roles, shared titles only

487 queries across 43 labels against 64,925 candidate duties. The candidate set contains the target label for 487 queries.

| Method | Hit at 1 | Hit at 5 | Supported at 5 | Macro at 5 | MRR at 5 | Empty | Wins / losses / ties |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed first five | 0.0% | 0.0% | 0.0% | 0.0% | 0.000 | 0 | 0 / 49 / 438 |
| BM25 | 1.4% | 10.1% | 10.1% | 12.3% | 0.046 | 0 | 0 / 0 / 487 |
| Local word vectors | 4.3% | 11.5% | 11.5% | 10.9% | 0.072 | 0 | 37 / 30 / 420 |
| Rank fusion | 2.7% | 11.7% | 11.7% | 13.3% | 0.058 | 0 | 26 / 18 / 443 |

After excluding queries with any remaining title words, 149 of 149 labels are available. Hit at five on this subset is 0.0% for Fixed first five, 4.7% for BM25, 4.0% for Local word vectors, 4.7% for Rank fusion.

Leaving out each label in turn, the difference in hit rate at five between rank fusion and BM25 ranges from +0.86 to +2.36 percentage points.

### Roles → Tech

1,000 queries across 1,000 labels against 1,046 candidate duties. The candidate set contains the target label for 0 queries.

| Method | Hit at 1 | Hit at 5 | Supported at 5 | Macro at 5 | MRR at 5 | Empty | Wins / losses / ties |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed first five | 0.0% | 0.0% | — | 0.0% | 0.000 | 0 | 0 / 0 / 1000 |
| BM25 | 0.0% | 0.0% | — | 0.0% | 0.000 | 0 | 0 / 0 / 1000 |
| Local word vectors | 0.0% | 0.0% | — | 0.0% | 0.000 | 0 | 0 / 0 / 1000 |
| Rank fusion | 0.0% | 0.0% | — | 0.0% | 0.000 | 0 | 0 / 0 / 1000 |

After excluding queries with any remaining title words, 0 of 264 labels are available. Hit at five on this subset is 0.0% for Fixed first five, 0.0% for BM25, 0.0% for Local word vectors, 0.0% for Rank fusion.

Leaving out each label in turn, the difference in hit rate at five between rank fusion and BM25 ranges from +0.00 to +0.00 percentage points.

### Roles → Tech, shared titles only

43 queries across 43 labels against 1,046 candidate duties. The candidate set contains the target label for 43 queries.

| Method | Hit at 1 | Hit at 5 | Supported at 5 | Macro at 5 | MRR at 5 | Empty | Wins / losses / ties |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed first five | 2.3% | 7.0% | 7.0% | 7.0% | 0.040 | 0 | 0 / 23 / 20 |
| BM25 | 37.2% | 60.5% | 60.5% | 60.5% | 0.476 | 0 | 0 / 0 / 43 |
| Local word vectors | 39.5% | 44.2% | 44.2% | 44.2% | 0.415 | 0 | 0 / 7 / 36 |
| Rank fusion | 44.2% | 58.1% | 58.1% | 58.1% | 0.487 | 0 | 2 / 3 / 38 |

After excluding queries with any remaining title words, 8 of 8 labels are available. Hit at five on this subset is 12.5% for Fixed first five, 62.5% for BM25, 37.5% for Local word vectors, 75.0% for Rank fusion.

Leaving out each label in turn, the difference in hit rate at five between rank fusion and BM25 ranges from -4.76 to +0.00 percentage points.

### O*NET task → sibling task

917 queries across 917 labels against 16,187 candidate duties. The candidate set contains the target label for 917 queries.

| Method | Hit at 1 | Hit at 5 | Supported at 5 | Macro at 5 | MRR at 5 | Empty | Wins / losses / ties |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed first five | 0.1% | 0.5% | 0.5% | 0.5% | 0.002 | 0 | 4 / 273 / 640 |
| BM25 | 13.1% | 29.9% | 29.9% | 29.9% | 0.188 | 0 | 0 / 0 / 917 |
| Local word vectors | 8.6% | 25.1% | 25.1% | 25.1% | 0.146 | 0 | 71 / 115 / 731 |
| Rank fusion | 11.2% | 27.9% | 27.9% | 27.9% | 0.172 | 0 | 51 / 69 / 797 |

Leaving out each label in turn, the difference in hit rate at five between rank fusion and BM25 ranges from -2.07 to -1.86 percentage points.

Wins, losses and ties compare each query with BM25 at five. Supported divides by queries whose label exists. Macro gives each label equal weight. MRR averages the reciprocal of the first correct rank, with zero beyond fifth. A dash means there is no denominator. The leave-one-label-out range is a sensitivity check.

## Structured experience minima

Of 1,068 Tech rows, 0 had no years value and 0 were ambiguous. There were 0 disagreements with the independent field reader, 0 in 1,068 checks at the minimum and 0 in 634 checks one month below a positive minimum.

These are boundary checks on a structured field. The datasets do not establish how well the system reads alternatives in prose, understands bilingual preferences, detects feed errors or helps a person find a useful job. Those need separate evidence.

## Decision

Keep the interactive example on its transparent word search. The comparison is diagnostic. Switching the shipped ranker would require independent assessments of actual duties under the same constraints on fresh, consented searches.
