# DATA

## 1. Sources and licences

| Source | Access | Terms and use here |
|---|---|---|
| [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) | `GET boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` | No key. `first_published` dates the opening. Never use `updated_at` as a change signal |
| [Lever Postings API](https://github.com/lever/postings-api) | `GET api.lever.co/v0/postings/{site}?mode=json&limit=100&skip=N` | No key. `createdAt`, `workplaceType`, `salaryRange` |
| [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api) | `GET api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true` | No key. `publishedAt` is the *last* publish date |
| Synthetic people, messages and planted postings | Made in this repo | Marked `synthetic: true` |
| [JTH](https://zenodo.org/records/21390581) | Owner supplies files | CC BY-NC 4.0. Never in git. EVAL_PLAN section 7 |

Open access to a feed is not permission to republish it. Pages link to the employer's posting and show only short quotes. `NOTICE` says that postings belong to their employers and gives a removal contact. `mr remove --opening ID` deletes an opening and its spans from every tracked file, adds the id to `data/removals.jsonl`, and refreshes `LOCK.json`; it is the only permitted edit to a frozen file, and `make report` must follow.

**Never collect from:** Elip, LinkedIn, Naukri, Indeed, or any page behind a login or bot check.

## 2. Boards

A probe on 25 December 2026 read 48 boards without error: **10,061** openings, of which **1,287** matched an Indian location. Counts will change.

```yaml
greenhouse: [stripe, groww, mongodb, toast, rubrik, databricks, gitlab, coinbase, datadog,
  elastic, okta, twilio, druva, razorpaysoftwareprivatelimited, inmobi, glance, sumologic,
  hackerrank, zscaler, samsara, turing, newrelic, commvault, purestorage, celonis, coupang, highradius]
lever: [meesho, cred, paytm, mindtickle, fampay, zeta, jumpcloud, hevodata, 100ms, coupa,
  veeva, sonatype, nium, gohighlevel]
ashby: [openai, sarvam, atlan, harvey, snowflake, airwallex, elevenlabs]
```

What the probe found in the India postings, using rough pattern matching:

| Finding | Count | Consequence |
|---|---|---|
| Open-ended minimum somewhere in the text | 783 | The trace example is common. Many are skill-level phrases |
| Experience range somewhere | 362 | Overlaps the row above |
| Pay in rupees, or a structured pay field | 33 | Holding unstated pay removes almost everything |
| Published in the last 7 / 14 / 30 days | 84 / 179 / 373 | Mornings must draw on all live openings, not new ones only |
| Largest board (Paytm) | 165 | A company cap is needed |

By title: software 494, sales and customer roles 176, data and ML 115, product 99, design 18, other 385. Design is too thin, so the four role families are `software`, `data_ml`, `product` and `gtm`.

## 3. Capture and freeze

```
mr preflight            # one request per host; writes reports/preflight.json
mr capture              # writes data/raw/{YYYY-MM-DD}/ and a manifest
mr freeze --date DATE   # writes data/frozen/
mr refetch              # restores raw text for openings still online; lists those gone or changed
mr corpus-verify        # checks the frozen corpus against the floors below
mr remove --opening ID  # employer removal request
```

- **Politeness:** one request per second per host, `User-Agent: morning-read/0.1`, `ETag` when offered, back off on 429, three tries at most.
- **Content hash:** SHA-256 of `canonical_text` (ARCHITECTURE section 4) plus title, location and structured fields.
- **`last_seen_live_at`:** set by every capture or refetch that lists the opening. The demo picks its example from this stored field, so the build needs no network.
- **After a refetch,** record how many content hashes still match. A changed posting cannot be read or judged against its frozen hash.
- **Closed:** only after two complete, successful polls without the id. An error or a short page never closes an opening.

**Choosing the corpus** (seed 20261225):

1. Keep India openings whose title maps to one of the four families.
2. Cap any company at 56 openings (8% of 700), chosen at random.
3. Take up to 640, sampled across families in proportion.
4. Add 60 openings outside India from the same boards, to exercise the location rules.

**Floors.** Target 700. `LOCK.json` stores `corpus_kind` (`public` or `invented`) and `target_met`. The company cap is 8% of the actual size.

| Corpus | `mr corpus-verify` |
|---|---|
| `public`, 600 or more | Passes, `target_met: true` |
| `public`, 400–599 | Passes, prints MISSED, `target_met: false` |
| `public`, below 400 | Fails. Follow MILESTONES section 5 |
| `invented` | Passes with exactly 120 openings |

## 4. Mornings

**Reconstructed mornings.** The five weekdays ending on the capture date. The pool for morning *t* is every frozen opening published on or before *t*. Known bias, to be printed on the page:

- openings that closed before capture are missing;
- Ashby dates are the last publish, not the original;
- this is a backlog being worked through, not a steady daily flow.

**Captured mornings.** `.github/workflows/capture.yml` can take a daily snapshot. It ships with manual start only; the owner decides whether to turn on the schedule. Only captured days may support a closed-job rate. They are reported separately and never mixed with reconstructed days.

## 5. What is committed

| Path | In git | Content |
|---|---|---|
| `data/boards.yaml`, `data/cities.yaml` | Yes | Lists above; city to country |
| `data/frozen/openings.jsonl` | Yes | id, URL, company, title, location text, dates, content hash |
| `data/frozen/fields.jsonl` | Yes | Merged typed fields, the only place with span text |
| `data/frozen/reader_fields.jsonl` | Yes | `ats`, `rules`, `model` and `reference` reads: values, offsets and hashes, no text |
| `data/frozen/people.jsonl` | Yes | Conversations, splits, hashes |
| `data/frozen/LOCK.json` | Yes | SHA-256 of each frozen file, `corpus_kind`, `target_met` |
| `evals/truth/*.jsonl` | Yes, sealed | Cards for the 240 people and the wide panel |
| `evals/planted.jsonl` | Yes | Invented postings and pairs with known answers |
| `fixtures/**/*.jsonl`, `fixtures/packs_manifest.jsonl` | Yes | Recorded model answers; what each pack contained |
| `prompts/`, `prompts/LOCK.json` | Yes | Templates and their hashes |
| `NOTICE`, `data/removals.jsonl` | Yes | Ownership notice; removed openings |
| `evals/human/` | Yes | Real human grades under rater codes, once they exist |
| `reports/report.json`, `report.md` | Yes | Results |
| `data/raw/`, `data/build/`, `data/cache/`, `data/licensed/` | **No** | Raw text, database, caches, JTH files |
| `work/` | **No** | Packs, rater packets and reference-check sheets, which contain raw text, and live outputs |
| `reports/private/` | **No** | JTH output |

`make check-license` fails on any of these in tracked files or git history:

- a span over 25 words or 200 characters;
- more than 6 distinct spans, overlapping spans, or more than 100 span words for one `content_hash`, counted across **all** tracked files together;
- span or quote text in `reader_fields.jsonl` or in a `read_posting`, `reference_read`, `adjudicate` or `judge_fit` fixture, unless the posting is invented;
- any tracked file under an ignored path above;
- a JTH column signature (`last_stage_reached`, `end_of_process_date`) outside `adapters/jth`, its tests and `docs/`;
- a path or string on the denied list in `scripts/check_license.py` (private notes and unrelated code named in MILESTONES section 1); the script, its tests, `.gitignore` and that section are exempt from the string check;
- a string over 400 characters in `data/frozen/openings.jsonl`, `fields.jsonl`, or the posting and judge fixtures.

## 6. Synthetic people

| Property | How it is drawn (seeded code) |
|---|---|
| Role family | software 40%, data_ml 20%, product 20%, gtm 20% |
| Years of experience | 0–2, 3–6, 7–12, 13+: 25% each, to one decimal place |
| Home city | Bengaluru 45%, Delhi NCR 20%, Mumbai 12%, Hyderabad 10%, Pune 7%, other 6% |
| Relocation | yes 40%, no 60% |
| Work modes accepted | all 50%, hybrid or remote 35%, remote only 15% |
| Pay floor | stated for 60%; amount from a table by family and band |
| Stretch appetite | `stretch` 50%, `steady` 50%, independent of everything else |
| Excluded companies | 0–2, from the board list |
| Skills | 6–10 from a table by family and band |

Splits are balanced across family and experience band. Names come from a committed invented list and never reach the matcher. The mix is a design choice, not anyone's user base, so results are also shown by band.

### Breaking the circle

1. **Code decides the truth.** The card is drawn before any posting is read by a person or model. Tables are committed first.
2. **A writer agent** turns one card into a conversation of 4–8 short turns. The appetite is mentioned for about 70% of people, pay is written in Indian formats, one limit is phrased as a negation, and about a third correct themselves once. The writer sees no postings and no field schema, and the card it gets has no canary token.
3. **People are frozen and hashed** before any policy runs.
4. **The matcher** sees only the redacted conversation. An import test keeps `evals/truth` out of the package.
5. **The judge** sees the same redacted conversation and the raw posting, not the card or any system output.
6. **Reference fields** come from two reads (`replicate` 0 and 1) by agents that see neither the system's fields nor each other. A third settles disagreements. The owner can check 50 by hand; the count, 0 until then, is on `/limits`.
7. **Separate roles.** No single agent context does more than one of: write people, read postings for the system, make reference reads, judge, write planted pairs, write post-freeze changes. Each recording role is a committed agent definition in `.claude/agents/` with only Read and Write tools and one pack path. The pack manifest records role and agent run id, and a test checks that no run id appears under two roles.

**What remains:** blindness is procedural, because these agents work in a checkout that also holds the spec and truth files; `/limits` says so. All of them are the same model family and may share mistakes. Only independent people can remove that doubt.

## 7. Recorded model answers

### Format

`fixtures/{task}/{first hex digit of key}.jsonl`, one object per line, sorted by key:

```json
{"key": "3f9a...", "task": "judge_fit", "prompt_version": "judge_fit@1", "schema_version": 1,
 "model_role": "judge", "replicate": 0, "input_refs": {"person": "sha256:...", "posting": "sha256:...", "fit_policy": "sha256:..."},
 "target_model": "claude-opus-5-6", "recorded_by": "claude-code-subagent",
 "recorded_at": "2026-12-26", "pack_id": "judge-0142",
 "response": {"grade": 2, "cannot_tell": false, "why": "...",
              "quote_ref": {"start": 1412, "end": 1442, "span_hash": "sha256:...", "multiple": false}},
 "usage": null}
```

`response` is the stored form: import has replaced each `quote` with a `quote_ref`. `usage` is null unless the API returned it. Never estimate it inside a fixture. All record formats are in SCHEMAS.md.

### Recording with subagents

```
mr packs plan --task judge_fit            # counts per group against the cap; writes nothing
mr packs export --task judge_fit          # skips keys already in fixtures; writes work/packs/*.json: prompt, inputs, schema
# each subagent reads its pack and writes work/answers/{pack_id}.json
mr packs import --task judge_fit          # validates, then writes fixtures
mr packs status                           # done, missing and rejected, per task
```

Import rejects an answer if the schema fails, a quote is not in the canonical text, a quote is shorter than one whole word (a judge's quote: shorter than three whole words), a span is too long, a judge's `why` repeats six or more consecutive words of the posting, the key already exists with a different response, or the pack id is unknown. The shortest-quote rule applies to answers imported after it was added on 25 December 2026; an earlier answer that would fail it is not edited or rejected: the count is reported to the owner. `/limits` says that import checks that a quote is in the text, not that it supports the answer. A rejected item goes back in a new pack, at most twice, then counts as unlabelled. Agents answer by reading. They must not write a script that generates answers.

**Save often.** Packs, answers and raw text exist only on the session's disk, which can be reclaimed. After every 10 packs: import, commit, push. Because export skips finished keys, work resumes where it stopped. Do all posting reads straight after the freeze of the corpus, while the raw text still matches.

### Workload

| Task | Items | Per pack | Packs |
|---|---|---|---|
| `write_person` | 240 | 10 | 24 |
| `read_person`, including 80 texts with an added cue | 320 | 20 | 16 |
| `read_posting` (system) | 700 | 10 | 70 |
| `reference_read`, replicates 0 and 1 | 1,400 | 10 | 140 |
| `adjudicate` (estimate) | 200 | 20 | 10 |
| `write_planted` | 160 | 20 | 8 |
| `judge_fit` | up to 4,000 | up to 15 | about 290 |
| `write_message`, `read_message`: 40 test messages and 5 demo examples | 90 | 20 | 5 |

That is about 560 packs. Each is one subagent run and counts against the plan's usage limits. If this overruns, cut in this order:

1. The second reference read, down to a random 150 postings
2. `pay-unstated-holds` judging (code-scored instead)
3. `stretch-1y-opt-in` judging (code-scored instead)
4. Calibration people, from 80 to 60

Never cut evaluation people, planted changes or the list of gains and losses.
