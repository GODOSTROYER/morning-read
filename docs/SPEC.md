# SPEC: morning-read

Version 2.0, 25 December 2026, revised after review. If two files disagree, this order wins: SPEC, EVAL_PLAN, ARCHITECTURE, DATA, SCHEMAS, MILESTONES, DEMO.

## 1. What is built

**morning-read** is a release check for the part of a career agent that decides what is worth sending. It has two halves that share one ledger.

1. **The morning read.** For each person and each open job it decides SEND, ASK or HOLD. A person gets at most three jobs a morning, and often none. Every decision traces back to a sentence in the posting and a sentence from the person.
2. **The change check.** It replays an old and a new version of the matching rules over the same people and the same five mornings of real public postings. It returns a verdict, intervals, and a list of estimated gains and losses.

### The single claim

> Given a change to the matching rules, morning-read estimates who gets a better or worse morning on a test panel, and blocks the change if the harm is measurable.

Four numbers test the claim. All are published whichever way they fall.

| # | Number | Target | What it depends on |
|---|---|---|---|
| 1 | Verdicts on 18 planted changes: 12 harmful and 6 harmless or helpful. Six harmful and three harmless ones are written by a separate agent after the check is frozen | Harmful: at least 9 of 12 BLOCK and 0 SHIP, with at least 3 of the later faults that break no rule caught by statistics alone. Harmless: 0 of 6 BLOCK | Invented people and rules in code, plus posting fields read by a model. No model grades fit |
| 2 | False verdicts of the complete check on at least 1,000 simulated panels | At most 7% BLOCK when a change is harmless. At most 5% SHIP when true harm sits exactly at the bad-jobs margin (+0.25) or the good-jobs margin (−0.50) per person-week. The third SHIP condition, at most 5 in 100 more people with three empty mornings in a row, uses the plain estimate with no allowance for chance, so its false-SHIP rate is not controlled; the simulation prints it and `/limits` says so | Simulation assumptions, printed beside it. No model |
| 3 | Mornings containing a bad job, against the risk stated beforehand, on 120 people not used for tuning | Stated: 10%. Published with its interval and coverage | A model judge, until humans label |
| 4 | Effect of one debatable rule change, `stretch-1y`, on those 120 people | None. The direction is unknown and must not be predicted in code or copy | A model judge, until humans label |

Numbers 1 and 2 lead the page because no model decides whether a match is good. Number 1 still relies on model-read posting fields.

### The rule changes that ship

| Policy id | Change from `base` | Role |
|---|---|---|
| `stretch-1y` | A person up to one year short of the stated minimum is no longer ruled out | **Headline, the only primary comparison** |
| `stretch-1y-opt-in` | The same, but only for people who said they want a stretch | Secondary, after the first release |
| `pay-unstated-holds` | For anyone with a pay floor, a job that states no pay is held instead of flagged | Secondary, after the first release |
| `panel-cap-12` | One job goes to at most 12 of the 240 people per morning | Secondary, after the first release, scored by code only |

Why `stretch-1y` is the headline: out-of-reach roles are a reported complaint about career agents, but ruling out everyone a few months short also loses good jobs, so the answer is not obvious. Holding jobs with unstated pay is a poor headline: a probe on 25 December 2026 found pay in rupees in only about 33 of 1,287 India postings, so that rule would empty most mornings for people with a pay floor.

## 2. Who it is for

- **First reader:** someone technical who opens the link with no guide and tries to break it.
- **Second reader:** a small engineering team that might run the check on its own logs.

The work is meant to accompany the owner's own two-minute account of using Elip, which only the owner can make. It follows the company's public request for applicants to show what is broken, and [the posting](https://www.ycombinator.com/companies/elip-ai/jobs/Z3IDeCh-software-engineer-intern-6-months-ppo-opportunity) that asks for work proved with an eval the author wrote.

## 3. What a visitor can do

| Page | Behaviour |
|---|---|
| `/` **Trace** | One job, four steps on one screen: source sentence, typed field, check result under the old and new rule, reason the person would read |
| `/morning/{person}` **One morning** | Zero to three jobs, what was set aside and by which rule, what still needs checking, and "what I know about you" with the source of each fact. Preferences can be edited and undone |
| `/changes` **Rule change** | Choose a shipped change to see its result, two effects with intervals, and estimated gains and losses. Each row opens its trace. Five controls explore other combinations and never show a verdict |
| `/try` **Paste a posting** | Paste text and get the same trace. No links are fetched |
| `/limits` | What is unproven, what failed, and the status of human labels, captured days and the hiring-outcome test |

The first release (MILESTONES R1) ships `/`, `/morning/{person}`, `/changes` for `stretch-1y`, and a short `/limits`, all scored by code and labelled so. Everything later improves those pages.

No model is called while a visitor uses these pages. All decisions run in deterministic code over stored fields. Any answer that a model recorded earlier is labelled as recorded.

## 4. Definitions

**Decision terms**

| Term | Exact meaning |
|---|---|
| **Opening** | One job as listed by one employer board: `{ats}:{board}:{posting_id}` |
| **Morning** | One of five weekday runs. **Person-week** = one person's five mornings |
| **Check** | A hard rule evaluated to `pass`, `fail` or `unknown`. `unknown` is never treated as `pass` |
| **Slate** | The three slots per person per morning, filled *before* the risk gate. A slot held by the gate is **not** refilled |
| **SEND** | In the slate, no check fails, and estimated risk is at or below the threshold λ |
| **ASK** | Not sent, exactly one check is `unknown`, and answering it `pass` would make it a SEND. At most one question per person per morning, and none repeated within 7 days |
| **HOLD** | Anything else that reached the slate, or an opening stopped by an `on_unknown: hold` rule |

**Quality terms**

| Term | Exact meaning |
|---|---|
| **Rule break** | A SEND whose stored fields and confirmed preferences give `fail` under the fixed reference checker (EVAL_PLAN 3.1). Must be zero |
| **Violation** | A SEND that contradicts the person's sealed true limits, scored by code against the reference fields. Reading errors can cause these |
| **Bad send** | A SEND that is a violation, or is graded 0 or 1 on the 0–3 "would a careful friend send this?" scale, or whose grade is `cannot_tell` or missing (EVAL_PLAN 5.4 also tests the opposite coding). "Closed when sent" is **not** included, because rebuilt mornings contain only jobs still open at capture; the page says "not measurable here" |
| **Good send** | A SEND that is not bad |
| **False silence** | A person-morning with no SEND although that morning's pool contained a good job not sent on an earlier morning. Good jobs slated and held that morning count. Split into gate-caused and filter-caused |
| **Coverage** | Sends divided by available slots. Always shown beside risk, so sending nothing cannot look like success |
| **Label coverage** | Share of changed person-job pairs that carry a label. Below 95% there is no full-label verdict |

**Verdicts:** `SHIP`, `BLOCK`, `NOT ENOUGH EVIDENCE`, `NO CHANGE`. Exact rules are in EVAL_PLAN section 5. `SHIP` and `BLOCK` are printed only for `stretch-1y` and the planted self-test. The word HOLD is used only for a job, never for a release.

## 5. Stated risk

- **On screen:** "No more than 1 morning in 10 should contain a bad job." This is α = 0.10 on the share of a person's five mornings with at least one bad send.
- λ is chosen by conformal risk control on 80 calibration people and tested on 120 different people.
- **What it promises, in these words:** "On average over repeated draws of the 80 calibration people and over new people drawn from the same generator, on these same postings and these same five mornings, for this label source, not counting closed jobs." The published threshold comes from one such draw, and one draw can give a threshold whose true rate is above 10%: about 1 threshold in 5 in the audit of 25 December 2026, usually by about one point. `make sim` measures this share, and the page prints it beside the promise.
- **What it does not promise:** new postings or new days, any one person, any subgroup, a changed policy that was not recalibrated, or truth when the labels came from a model. "New postings or new days" is printed beside number 3, with the stress test in EVAL_PLAN section 4.
- The bad share *of jobs sent* is a different number. It must appear next to the risk in type at least as large.
- Sending almost nothing is not a pass. EVAL_PLAN section 4 fixes the wording.
- Simulation before the build (25% of slate jobs bad, moderate score): the rule kept about 42% of good slate jobs and left about 32% of mornings empty. Expect a visible cost and show it.

## 6. Scope

**In version 1**

- Greenhouse, Lever and Ashby capture; typed fields with quoted spans
- Three-state checks; one transparent risk model; repeat, company and panel limits
- The send gate, replay, verdict and planted changes
- A small preference-change component with the **both-ways rule**: while a possible change is unconfirmed, send only jobs that pass under both readings, hold the rest, and ask one question if the answer changes the list
- Loss accounting: every good job not sent is assigned to exactly one stage
- A labelling kit for independent people
- An opt-in adapter for one public hiring-outcome dataset

**Not in version 1**

Auto-apply, résumé tailoring, a chat agent, an MCP server, message delivery, accounts, company shortlists, consent or fee ledgers, ghost-job verdicts, embeddings, a vector database, LLM reranking, fine-tuning, off-policy estimators, a running OpenSearch or Postgres service, throughput claims, link fetching in `/try`, and any collection from Elip, LinkedIn, Naukri or Indeed.

## 7. Rules (from constraints C1–C7)

| Id | Rule |
|---|---|
| **R1** | No Elip data. No automated access to Elip of any kind. Its [EULA](https://tryelip.ai/eula) and [Company Terms](https://tryelip.ai/company-terms) restrict scraping, reverse engineering and unofficial automation. Only the owner may use Elip, by hand. The repo makes no statement about faults in Elip |
| **R2** | Every model call goes through `model_client`. Tests and the demo run in replay mode with no key and no network. A missing fixture is an error, never a silent live call |
| **R3** | No bulk posting text in git. Allowed: ids, URLs, titles, hashes, dates, typed fields, and quoted spans of at most 25 words and 200 characters. Limit: 6 distinct, non-overlapping spans and 100 words in total per `content_hash`, counted across every tracked file. Only `merged` fields store span text; every other reader and the judge store offsets and a hash. `NOTICE` says postings belong to their employers and gives a removal contact |
| **R4** | JTH data (CC BY-NC 4.0) and anything derived from it never enter git. The adapter refuses to run without `MR_ACCEPT_JTH_NC=1`. No JTH result, including aggregates, appears in this repo, the demo, the video or any message to the company unless the dataset authors have agreed in writing to use in a job application; even then it goes in a separate research repo |
| **R5** | Every published number has a baseline, an interval or a stated reason for none, and a row in `reports/report.json`. Losses to simple baselines are published |
| **R6** | No claim of being the earliest or only work of its kind. Prior work is credited in PRIOR_ART.md |
| **R7** | Python 3.12, FastAPI, SQLite through SQLAlchemy Core. `make demo` starts everything |
| **R8** | Ranking inputs come from an allowlist without name, pronoun, college, age, gender, religion, caste, nationality or family status. Swap tests run in CI. No group is ever inferred from a name, and invented names carry no group label |
| **R9** | All people are synthetic. No real personal data. Text typed into **any** box is held in memory for at most one hour, is never written to disk, and never appears in access or error logs. Each box says "Don't enter real personal details. Nothing is saved." |
| **R10** | The page always shows: people are synthetic, mornings are reconstructed, how fit was scored (by code or by a model), and human labels N of 240 planned |

## 8. What would make this fail

- The check ships a planted harmful change, or blocks a harmless one. Publish it as the lead result.
- The realised bad-morning rate has an interval entirely above 10%. The page says "stated risk not supported".
- Almost nothing is sent. The page says "not a meaningful test".
- `stretch-1y` returns NOT ENOUGH EVIDENCE. This is quite likely (EVAL_PLAN 5.6). Publish it. Do not change margins, people or prompts to get a different answer.
- Job boards are unreachable from the build environment. Tell the owner which setting to change, build what needs no network, and stop before capture (MILESTONES section 1). Only if the setting cannot change, build on invented postings, label every page "invented postings", and withhold numbers 3 and 4.
