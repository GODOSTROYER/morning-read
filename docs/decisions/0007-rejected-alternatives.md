# 0007. Rejected alternatives: LLM reranking, embeddings, company side

## The usual approach

Fetch candidates by embedding similarity, let a language model rerank them, and predict whether the
company would say yes as well.

## What was chosen

None of the three. Hard checks remove jobs first. Every survivor is then scored by one logistic
regression over eleven named features. BM25 word matching supplies one of them. The company side is
recorded as unknown: `p_company_yes` is always null, with the status `not_estimated`.

## Why

**LLM reranking.** Model grades are to be the label for two of the four main numbers. If a similar model
also ranked, the label and the ranking could share the same mistakes, and agreement would look like
quality. A model's order is also hard to trace to a sentence, and each new policy would need new
recorded answers. Published evidence is mixed by job family (51job, in `docs/PRIOR_ART.md`).

**Embeddings.** They help to find a few hundred candidates among very many. With 700 postings, all
survivors can be scored, so there is nothing to retrieve. A similarity value would also be one more
input that cannot be explained to the person.

**Company side.** There is no data here about what companies decide, and any number would be a guess.
The adapter for JTH, a public hiring-outcome dataset, tests the gating method and not these matches. It
has run on invented rows only.

## Where it still fails

- **None of this was measured.** No reranker or embedding arm was built. These are design choices, not a
  finding that the alternatives do worse.
- **Word matching misses meaning.** Two names for one skill match only if `data/skills.yaml` lists them as
  aliases. BM25 sees the title, kind of role and skills, not the full posting text.
- **The model is linear.** It cannot learn that a short shortfall matters less when the skills fit very
  well.
- **The argument from size ends with size.** With far more postings, a retrieval step would be needed, and
  it would add a stage at which good jobs can be lost. `search.SearchIndex` is a place to add one. Only
  the in-memory version exists.
- **"Good" means good for the person.** A job that would never answer them still counts as a good send.
- **The circle is smaller, not gone.** The posting fields, the reference fields and the grades all come
  from one model family. Only independent people can settle that, and none have labelled yet.
