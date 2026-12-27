# Finding work behind a title

A visitor can [run the local example](http://127.0.0.1:8000/discover) after `make demo`.
It uses invented jobs and simple word matching. These offline experiments ask
narrower questions about transferring duties across sources and preserving
search slots. They are separate from the release decision and its people.

## Fixed plan

The plan, implementations and test cases go into Git before the first measurement.
Keep all directions and methods, including unsupported queries and failures.
No training, prompt changes, human judgments or selection of a winning release
policy are part of this experiment. The experiment has no pass threshold.

1. **Search in both directions.** Use the description from Roles and the
   responsibilities alone from Tech. Hold out the whole query source. Blank
   titles or duties are filtered by the reader before the split counts begin.
   Normalize titles by case and whitespace. Remove complete title token spans
   from each duty. Keep C++ and C# distinct. Reject placeholders, remove duties
   with conflicting labels and collapse duplicate duties. Exclude queries with
   exact cross-source matches before or after masking, then those sharing at
   least 80% of their distinct words by Jaccard similarity with a candidate.
   Templates and paraphrases can remain.
2. **Choose queries without looking at outcomes.** Sort on the SHA-256 digest of
   seed 17, a zero byte and the cleaned duty. Cap the candidate set at 100,000
   rows and each query sample at 1,000. In each direction also draw from titles
   present in the candidate set before capping the queries. This makes overlap
   inspectable even when the label vocabularies differ sharply. It is a separate,
   easier sample. For both samples, report a subset where no non-stopword from
   the normalized title remains in the query, without changing the rankings.
3. **Keep the answer out of the index.** Build a temporary SQLite index for each
   candidate source with blank titles, duties as text and only an unindexed
   numeric key. No query document contributes to vocabulary, word frequency or
   embeddings. Search the first 64 distinct terms from at most 8,192 characters.
   Score the first five rows, including repeated titles. Compare the same
   hash-ordered five rows for every query, FTS5 BM25, cosine ranking from local
   mean word vectors and equal reciprocal rank fusion with offset 60. A word
   absent from the index vocabulary cannot contribute. Ties use candidate
   order. The interactive demo uses its own small BM25 implementation.
4. **Score an observable association.** Check exact normalized title at one and
   five, reciprocal rank up to five and the equally weighted per-title rate.
   Missing titles and empty rankings count as misses. Also give the conditional
   rate where a matching title exists. Pair every method against BM25 by
   query. Recalculate the difference after removing each distinct label in
   turn. Agreement with a title cannot establish usefulness, especially when
   the aim is to find *different* titles. Model pretraining overlap is unknown.
5. **Hold out occupational tasks.** In the O*NET® database, hide titles and codes,
   remove shared or duplicate tasks and require at least two distinct tasks
   per occupation. Hold out the first task per occupation in SHA-256 order,
   with at most 1,000 occupations. Remove candidate duties with Jaccard at
   least 0.80 against any query. Remove unsupported queries without replacement.
   Score the same methods by matching the hidden occupation code. Other valid
   occupations can also perform a task.
6. **Count remote slots.** Use each distinct nonempty Future title once.
   Withhold the first matching job by text ID. Search titles and skills using
   the demo's BM25. Only an explicit Yes satisfies remote work. Compare the
   first five eligible results with filtering an unrestricted five without
   backfill. Ties use text ID. This isolates the cost of truncating early.
   A remote flag says nothing about which countries or hours are allowed.
7. **Check lower bounds.** Compare the Tech years adapter with an independent
   reader of simple numeric minima and ranges. Exercise the experience rule
   at the lower bound and one month below each positive minimum. Do not infer
   that a maximum is irrelevant or that this tests alternatives in prose.

## Inputs and changes

All inputs are versioned or pinned by SHA-256 in
[`build.py`](../../src/morning_read/discovery/build.py).
No source rows, vectors or weights are redistributed. Only aggregate counts
and rates are published. The three Kaggle sources are synthetic.

| Input | Source and terms | Use |
|---|---|---|
| Roles | [smailcemahin, Synthetic Job Descriptions](https://www.kaggle.com/datasets/smailcemahin/synthetic-job-descriptions-65k-roles), version 1, [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0) | Project the Parquet file to title and description. Ignore its supplied search index. |
| Tech | [adityarajsrv, Job Descriptions 2025](https://www.kaggle.com/datasets/adityarajsrv/job-descriptions-2025-tech-and-non-tech-roles), version 1, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Normalize title and responsibilities. Check years separately. |
| Future | [ahsanneural, Future Jobs & Skills Demand 2025](https://www.kaggle.com/datasets/ahsanneural/future-jobs-and-skills-demand-2025), version 1, [CC0](https://creativecommons.org/publicdomain/zero/1.0/) | Project to job ID, title, skills and remote option. |
| Occupational tasks | [O*NET® 31.1 Database](https://www.onetcenter.org/database.html), [CC BY 4.0](https://www.onetcenter.org/license_db.html) | Use only the task statements table. Clean, mask and split tasks as above. |
| Local vectors | [minishlab/potion-base-8M](https://huggingface.co/minishlab/potion-base-8M/tree/bf8b056651a2c21b8d2565580b8569da283cab23), MIT | Use its tokenizer and embedding matrix locally. Word pooling here is specific to this experiment. |

The O*NET® database is from the U.S. Department of Labor, Employment and
Training Administration (USDOL/ETA). O*NET® is its trademark. This project
transformed the data as described above. USDOL/ETA has not endorsed,
approved or tested these changes.

## Reproduce

```sh
make m10
uv sync --frozen --extra discovery
uv run --frozen --extra discovery python -m morning_read.discovery.build --benchmark --fetch
uv run --offline --frozen --extra discovery python experiments/discovery/smoke.py
OPENBLAS_NUM_THREADS=1 uv run --offline --frozen --extra discovery python -m morning_read.discovery.benchmark --run
uv run --offline --frozen python -m morning_read.discovery.benchmark --check
```

Only the install and the explicit fetch need a network. Omit `--fetch` if the
files are already in `data/licensed/discovery/`. A changed file stops the run.
Use the locked Python 3.12 environment. Floating point or tie differences are
possible across architectures. The public [results](RESULTS.md) are generated
from [the report](reports/report.json). The check compares the publication,
protocol fingerprint and pinned inputs. Repeating the measurement is a stronger
check and requires the optional local inputs.

For the next test, ask consenting people to choose a duty before seeing any
candidates. Compare the two top fives under identical constraints. Blind the
order, count both gains and losses, and keep empty lists in the denominator.
A person must judge whether the work is actually worth considering.
